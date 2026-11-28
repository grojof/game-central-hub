import asyncio
import json
import logging
import subprocess
import threading
from functools import partial
from pathlib import Path

from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import database
from auth_utils import get_current_user
from core.process_manager import process_manager
from core.backup_manager import create_backup
from routers.backups import backup_row_html, list_import_candidates
from core.driver_loader import get_driver, list_drivers
from core.steamcmd_manager import detect_steamcmd
import time
from html import escape

from core import game_runs, jobs, messages, server_service, steamcmd_job

router = APIRouter()
BASE_DIR = Path(__file__).parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _cfg(request: Request) -> dict:
    return request.app.state.config


def _steamcmd_default_dir(config: dict) -> str:
    configured = config.get("paths", {}).get("steamcmd")
    return str(configured) if configured else r"C:\steamcmd"


async def _get_instance_or_404(instance_id: int):
    inst = await database.get_instance(instance_id)
    if not inst:
        raise Exception(f"Server instance {instance_id} not found")
    return inst


# ── Server list / add ─────────────────────────────────────────────────────────

@router.get("/add", response_class=HTMLResponse)
async def add_server_page(request: Request, user=Depends(get_current_user)):
    drivers = list_drivers()
    default_path = _cfg(request)["paths"]["servers_base"]
    driver_requires = {d.driver_name: d.requires for d in drivers}
    return templates.TemplateResponse(
        request,
        "server_add.html",
        context={
            "drivers": drivers,
            "default_path": default_path,
            "steamcmd_default_dir": _steamcmd_default_dir(_cfg(request)),
            "driver_requires": driver_requires,
            "user": user,
        },
    )


@router.post("", response_class=HTMLResponse)
async def create_server(
    request: Request,
    name: str = Form(...),
    driver_name: str = Form(...),
    install_path: str = Form(...),
    user=Depends(get_current_user),
):
    instance_id = await database.create_instance(name, driver_name, install_path)
    return RedirectResponse(url=f"/servers/{instance_id}", status_code=303)


# ── Server detail ─────────────────────────────────────────────────────────────

@router.get("/{instance_id}", response_class=HTMLResponse)
async def server_detail(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    row = await _row(inst, driver)
    stats = {"running": row["state"] in ACTIVE_STATES, "state": row["state"], "pid": row.get("pid"),
             "started_at": row.get("started_at")}
    backup_dir = _cfg(request)["paths"]["backups"]
    backups = await database.sync_backups(instance_id, backup_dir)

    config_from_db = json.loads(inst["config_json"] or "{}")

    # Try to merge with the actual config file on disk
    if driver:
        disk_cfg = driver.read_config_file(inst["install_path"])
        config = {**config_from_db, **disk_cfg}
        schema = driver.get_config_schema()
    else:
        config = config_from_db
        schema = []

    return templates.TemplateResponse(
        request,
        "server_detail.html",
        context={
            "server": inst,
            "driver": driver,
            "stats": stats,
            "runtime": row,
            "crash_reason": messages.render(row.get("last_reason")) if row.get("last_reason") else "",
            "install_fragment": await _install_fragment_for(instance_id),
            "ui": {key.removeprefix("ui."): messages.render(messages.message(key))
                   for key in messages.CATALOG if key.startswith("ui.")},
            "config": config,
            "config_schema": schema,
            "backups": backups,
            "user": user,
            "steamcmd_default_dir": _steamcmd_default_dir(_cfg(request)),
            "has_mods": driver is not None and hasattr(driver, "list_mods"),
            "import_candidates": list_import_candidates(backup_dir),
            "import_dir": str(Path(backup_dir) / "import"),
        },
    )


# ── Controls fragment (polling) ──────────────────────────────────────────────

ACTIVE_STATES = ("starting", "running", "stopping")


async def _row(inst: dict, driver) -> dict:
    return await asyncio.to_thread(server_service.runtime_row, inst, driver)


@router.get("/{instance_id}/controls", response_class=HTMLResponse)
async def server_controls(instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    row = await _row(inst, get_driver(inst["driver_name"]))
    return HTMLResponse(_controls_fragment(row))


# ── Process control ───────────────────────────────────────────────────────────

def _start(request: Request, inst: dict, driver) -> dict:
    server_service.runtime_row(inst, driver)
    config = json.loads(inst["config_json"] or "{}")
    return game_runs.start(inst["id"], driver, inst["install_path"], config, _cfg(request)["paths"]["data"])


@router.post("/{instance_id}/start", response_class=HTMLResponse)
async def start_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        return HTMLResponse('<span class="text-red-400">Driver not found</span>', status_code=400)
    try:
        row = await asyncio.to_thread(_start, request, inst, driver)
    except game_runs.StartRefused as exc:
        return _refused(server_service.Refused(exc.message))
    return HTMLResponse(_controls_fragment(row))


@router.post("/{instance_id}/stop", response_class=HTMLResponse)
async def stop_server(instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    await _row(inst, get_driver(inst["driver_name"]))
    row = await asyncio.to_thread(game_runs.stop, instance_id)
    return HTMLResponse(_controls_fragment(row))


def _restart(request: Request, inst: dict, driver) -> dict:
    server_service.ensure_no_active_job(inst["id"])
    game_runs.stop(inst["id"])
    deadline = time.monotonic() + 60
    while server_service.runtime_row(inst, driver)["state"] in ACTIVE_STATES:
        if time.monotonic() > deadline:
            raise server_service.Refused(messages.message("server.restart.not_stopped"))
        time.sleep(0.25)
    return _start(request, inst, driver)


@router.post("/{instance_id}/restart", response_class=HTMLResponse)
async def restart_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        return HTMLResponse('<span class="text-red-400">Driver not found</span>', status_code=400)
    try:
        row = await asyncio.to_thread(_restart, request, inst, driver)
    except server_service.Refused as exc:
        return _refused(exc)
    except game_runs.StartRefused as exc:
        return _refused(server_service.Refused(exc.message))
    return HTMLResponse(_controls_fragment(row))


_STATE_STYLE = {
    "running": ("bg-emerald-400 animate-pulse", "text-emerald-400"),
    "starting": ("bg-sky-400 animate-pulse", "text-sky-400"),
    "stopping": ("bg-amber-400 animate-pulse", "text-amber-300"),
    "installing": ("bg-sky-400 animate-pulse", "text-sky-400"),
    "crashed": ("bg-red-500", "text-red-400"),
}


def _controls_fragment(row: dict) -> str:
    """Status dot and label from the stored state; ``data-running`` keeps the page's script working."""
    state = row["state"]
    dot, colour = _STATE_STYLE.get(state, ("bg-slate-600", "text-slate-500"))
    label = escape(messages.render(messages.message(f"state.{state}")))
    running = "1" if state in ACTIVE_STATES else "0"
    busy = "1" if state == "installing" else "0"
    reason = ""
    if state == "crashed" and row.get("last_reason"):
        reason = (f'<span class="text-red-400 text-xs ml-2" data-crash-reason="1">'
                  f'{escape(messages.render(row["last_reason"]))}</span>')
    return (f'<span class="w-2 h-2 rounded-full {dot} inline-block"></span>'
            f'<span class="{colour} text-xs font-medium ml-1" data-state="{state}">{label}</span>'
            f'<span class="hidden" data-running="{running}" data-busy="{busy}"></span>{reason}')

# ── Install / Update / Repair via SteamCMD (jobs) ─────────────────────────────

_job_tasks: set[asyncio.Task] = set()


def steamcmd_command(steamcmd_path: Path) -> list[str]:
    """The command that runs SteamCMD (tests replace it with the recorded-output fake)."""
    return [str(steamcmd_path)]


def _refused(exc: server_service.Refused) -> HTMLResponse:
    text = escape(messages.render(exc.message))
    return HTMLResponse(f'<p class="text-red-400 text-xs" data-refused="1">{text}</p>', status_code=exc.status)


@router.post("/{instance_id}/install", response_class=HTMLResponse)
async def install_server(request: Request, instance_id: int, kind: str | None = Form(None),
                         user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        return HTMLResponse('<p class="text-red-400 text-xs">Driver no encontrado.</p>', status_code=400)
    if kind is not None and kind not in server_service.JOB_KINDS:
        return _refused(server_service.Refused(messages.message("server.install.bad_kind"), status=400))
    if getattr(driver, "steam_app_id", None) is None:
        return HTMLResponse('<p class="text-yellow-400 text-xs">'
                            f'{escape(messages.render(messages.message("server.install.not_supported")))}</p>')

    status = detect_steamcmd(_cfg(request), include_version=False)
    if not status["detected"]:
        return HTMLResponse(f'<p class="text-red-400 text-xs">{escape(status["message"])}</p>', status_code=400)
    steamcmd_path = Path(status["path"])
    if not steamcmd_path.is_file():
        return HTMLResponse('<p class="text-red-400 text-xs">SteamCMD no encontrado en la ruta configurada.</p>',
                            status_code=400)

    data_dir = _cfg(request)["paths"]["data"]
    try:
        job, install_request = await asyncio.to_thread(
            server_service.prepare_install, inst, driver, kind, steamcmd_command(steamcmd_path),
            steamcmd_path.parent, data_dir)
    except server_service.Refused as exc:
        return _refused(exc)

    task = asyncio.create_task(asyncio.to_thread(steamcmd_job.run_install_job, job["id"], install_request))
    _job_tasks.add(task)
    task.add_done_callback(_job_tasks.discard)
    return HTMLResponse(_install_progress_fragment(instance_id, _job_html(instance_id, job), polling=True))


@router.get("/{instance_id}/install/status", response_class=HTMLResponse)
async def install_status(instance_id: int, user=Depends(get_current_user)):
    active = await asyncio.to_thread(jobs.active_job, instance_id)
    job = active or await asyncio.to_thread(jobs.last_job, instance_id)
    return HTMLResponse(_install_progress_fragment(instance_id, _job_html(instance_id, job), polling=active is not None))


@router.post("/{instance_id}/install/cancel", response_class=HTMLResponse)
async def cancel_install(instance_id: int, user=Depends(get_current_user)):
    active = await asyncio.to_thread(jobs.active_job, instance_id)
    if active is None:
        text = escape(messages.render(messages.message("job.cancel.nothing")))
        return HTMLResponse(_install_progress_fragment(instance_id, f'<p class="text-xs text-slate-400">{text}</p>',
                                                       polling=False))
    if not jobs.request_cancel(active["id"]):
        return _refused(server_service.Refused(messages.message("job.cancel.not_here")))
    text = escape(messages.render(messages.message("job.cancel.requested")))
    return HTMLResponse(_install_progress_fragment(instance_id, f'<p class="text-xs text-amber-300">{text}</p>',
                                                   polling=True))


def _job_html(instance_id: int, job: dict | None) -> str:
    if job is None:
        return f'<p class="text-xs text-slate-400">{escape(messages.render(messages.message("job.status.idle")))}</p>'
    if job["status"] in ("queued", "running"):
        phase_key = f"job.phase.{job.get('phase') or 'starting'}"
        phase = messages.render(messages.message(phase_key)) if phase_key in messages.CATALOG else job.get("phase")
        progress = f" {job['progress']:.0f}%" if job.get("progress") is not None else ""
        cancel = escape(messages.render(messages.message("job.cancel.action")))
        return (
            '<div class="text-xs text-slate-300 flex items-center gap-2" data-job-status="running">'
            '<span class="w-3 h-3 rounded-full border-2 border-sky-400 border-t-transparent animate-spin inline-block"></span>'
            f'<span>{escape(str(phase))}{progress}</span>'
            f'<button class="ml-2 underline text-slate-400" hx-post="/servers/{instance_id}/install/cancel" '
            f'hx-target="#install-progress" hx-swap="outerHTML">{cancel}</button>'
            '</div>'
        )
    colour = {"succeeded": "text-emerald-400", "failed": "text-red-400"}.get(job["status"], "text-amber-300")
    text = escape(messages.render(job.get("result"))).replace("\n", "<br>")
    link = ""
    if job.get("log_path"):
        label = escape(messages.render(messages.message("ui.job_log")))
        link = (f' <a class="underline text-slate-400" target="_blank" '
                f'href="/servers/{instance_id}/jobs/{job["id"]}/log">{label}</a>')
    return f'<div class="text-xs {colour}" data-job-status="{job["status"]}">{text}{link}</div>'


def _install_progress_fragment(instance_id: int, html: str, polling: bool) -> str:
    if polling:
        return (
            f'<div id="install-progress" '
            f'hx-get="/servers/{instance_id}/install/status" '
            f'hx-trigger="every 2s" '
            f'hx-swap="outerHTML">'
            f'{html}'
            f'</div>'
        )
    return f'<div id="install-progress">{html}</div>'

async def _install_fragment_for(instance_id: int) -> str:
    """What the install area shows when the page loads: the active job (polling) or the last one."""
    active = await asyncio.to_thread(jobs.active_job, instance_id)
    job = active or await asyncio.to_thread(jobs.last_job, instance_id)
    if job is None:
        return ""
    return _install_progress_fragment(instance_id, _job_html(instance_id, job), polling=active is not None)


def _log_inside(path: str | None, folder: Path) -> Path | None:
    """The log file only if it really is inside the panel's own log folder (never any other path)."""
    if not path:
        return None
    try:
        resolved = Path(path).resolve()
        if resolved.is_file() and resolved.is_relative_to(folder.resolve()):
            return resolved
    except (OSError, ValueError):
        pass
    return None


def _log_response(path: Path | None) -> PlainTextResponse:
    if path is None:
        return PlainTextResponse("Log not found.", status_code=404)
    return PlainTextResponse(path.read_text(encoding="utf-8", errors="replace"))


@router.get("/{instance_id}/runs/latest", response_class=PlainTextResponse)
async def latest_run_log(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    row = await _row(inst, get_driver(inst["driver_name"]))
    folder = Path(_cfg(request)["paths"]["data"]) / "runs" / str(instance_id)
    return _log_response(_log_inside(row.get("run_log"), folder))


@router.get("/{instance_id}/jobs/{job_id}/log", response_class=PlainTextResponse)
async def job_log(request: Request, instance_id: int, job_id: int, user=Depends(get_current_user)):
    job = await asyncio.to_thread(jobs.get_job, job_id)
    if not job or job["server_id"] != instance_id:
        return _log_response(None)
    return _log_response(_log_inside(job.get("log_path"), Path(_cfg(request)["paths"]["data"]) / "jobs"))


# ── Worlds (driver-specific) ─────────────────────────────────────────────────

@router.get("/{instance_id}/worlds")
async def list_worlds(instance_id: int, user=Depends(get_current_user)):
    inst = await database.get_instance(instance_id)
    if not inst:
        return JSONResponse({"worlds": []})
    driver = get_driver(inst["driver_name"])
    if not driver or not hasattr(driver, "list_worlds"):
        return JSONResponse({"worlds": []})
    loop = asyncio.get_running_loop()
    worlds = await loop.run_in_executor(None, driver.list_worlds, inst["install_path"])
    return JSONResponse({"worlds": worlds})


# ── Mods (driver-specific) ───────────────────────────────────────────────────

@router.get("/{instance_id}/mods")
async def list_mods(instance_id: int, user=Depends(get_current_user)):
    inst = await database.get_instance(instance_id)
    if not inst:
        return JSONResponse({"mods": []})
    driver = get_driver(inst["driver_name"])
    if not driver or not hasattr(driver, "list_mods"):
        return JSONResponse({"mods": []})
    loop = asyncio.get_running_loop()
    mods = await loop.run_in_executor(None, driver.list_mods, inst["install_path"])
    return JSONResponse({"mods": mods})


def _download_and_install_mod(driver, install_path: str, steamcmd_path: str, mod_id: str) -> dict:
    """Run SteamCMD to download a workshop item, then copy its paks into Mods/.
    Blocking — call via run_in_executor."""
    cmd = driver.get_workshop_download_command(steamcmd_path, mod_id)
    logger.info("Downloading workshop mod %s via SteamCMD", mod_id)
    result = subprocess.run(
        cmd,
        cwd=str(Path(steamcmd_path).parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    output = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
    # SteamCMD self-updates and may return non-zero even on success; rely on the
    # presence of the downloaded files (install_downloaded_mod raises if missing).
    if "ERROR! Download item" in output or "Failed" in output:
        logger.warning("SteamCMD reported issues downloading mod %s:\n%s", mod_id, output[-1000:])
    return driver.install_downloaded_mod(install_path, steamcmd_path, mod_id)


@router.post("/{instance_id}/mods")
async def add_mod(request: Request, instance_id: int, body: dict, user=Depends(get_current_user)):
    inst = await database.get_instance(instance_id)
    if not inst:
        return JSONResponse({"error": "Instance not found"}, status_code=404)
    try:
        await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)
    except server_service.Refused as exc:   # SteamCMD must not write the game folder twice at once
        return JSONResponse({"error": messages.render(exc.message)}, status_code=exc.status)
    driver = get_driver(inst["driver_name"])
    if not driver or not hasattr(driver, "get_workshop_download_command"):
        return JSONResponse({"error": "Este driver no soporta mods"}, status_code=400)
    mod_id = (body.get("mod_id") or "").strip()
    if not mod_id:
        return JSONResponse({"error": "Falta el ID del mod"}, status_code=400)

    status = detect_steamcmd(_cfg(request), include_version=False)
    if not status["detected"]:
        return JSONResponse(
            {"error": "SteamCMD no detectado. Instálalo antes de descargar mods."},
            status_code=400,
        )

    loop = asyncio.get_running_loop()
    try:
        info = await loop.run_in_executor(
            None, _download_and_install_mod, driver, inst["install_path"], status["path"], mod_id
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except FileNotFoundError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except subprocess.TimeoutExpired:
        return JSONResponse(
            {"error": "La descarga del mod superó el tiempo de espera (10 min)."},
            status_code=504,
        )
    except Exception as e:
        logger.exception("Error adding mod %s", mod_id)
        return JSONResponse({"error": f"Error al instalar el mod: {e}"}, status_code=500)
    return JSONResponse({"ok": True, "mod_id": mod_id, "mod": info})


@router.delete("/{instance_id}/mods/{mod_id}")
async def remove_mod(instance_id: int, mod_id: str, user=Depends(get_current_user)):
    inst = await database.get_instance(instance_id)
    if not inst:
        return JSONResponse({"error": "Instance not found"}, status_code=404)
    driver = get_driver(inst["driver_name"])
    if not driver or not hasattr(driver, "remove_mod"):
        return JSONResponse({"error": "Driver does not support mods"}, status_code=400)
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, driver.remove_mod, inst["install_path"], mod_id)
    return JSONResponse({"ok": True, "mod_id": mod_id})


# ── Log viewer ───────────────────────────────────────────────────────────────

def _log_level_class(line: str) -> str:
    lower = line.lower()
    if ": error:" in lower or "logoutputdevice: error" in lower or "fatal error" in lower:
        return "log-error"
    if ": warning:" in lower or "logoutputdevice: warning" in lower:
        return "log-warn"
    return "log-info"


@router.get("/{instance_id}/logs", response_class=HTMLResponse)
async def server_logs(instance_id: int, lines: int = 500, user=Depends(get_current_user)):
    from html import escape
    inst = await database.get_instance(instance_id)
    driver = get_driver(inst["driver_name"]) if inst else None
    log_path = driver.get_log_path(inst["install_path"]) if driver and inst else None

    if not log_path or not Path(log_path).exists():
        return HTMLResponse(
            '<div class="text-slate-500 text-xs italic py-4">Log no disponible todavía.</div>'
        )

    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
        tail = text.splitlines()[-lines:]
        rows = "".join(
            f'<div class="log-line {_log_level_class(line)}">{escape(line)}</div>'
            for line in tail
        )
        return HTMLResponse(f'<div class="log-lines font-mono text-xs">{rows}</div>')
    except Exception as e:
        return HTMLResponse(f'<div class="text-red-400 text-xs">Error leyendo log: {e}</div>')


# ── Config ────────────────────────────────────────────────────────────────────

@router.post("/{instance_id}/config", response_class=HTMLResponse)
async def save_config(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])

    form = await request.form()
    schema = driver.get_config_schema() if driver else []

    # Password inputs are rendered empty (never echoed back to the browser);
    # an empty submission means "keep the current one". The file on disk wins
    # over the DB copy when the driver manages one, so a group/password removed
    # from the game's config is not resurrected from stale DB values.
    previous: dict = json.loads(inst["config_json"] or "{}")
    if driver:
        disk_cfg = driver.read_config_file(inst["install_path"])
        if disk_cfg:
            previous = disk_cfg

    new_config: dict = {}
    for field in schema:
        if field.type == "password":
            new_config[field.key] = form.get(field.key, "") or previous.get(field.key, "")
        elif field.type == "checkbox":
            new_config[field.key] = field.key in form
        elif field.type == "number":
            raw = form.get(field.key, "")
            try:
                new_config[field.key] = int(raw) if raw else field.default
            except ValueError:
                new_config[field.key] = field.default
        else:
            new_config[field.key] = form.get(field.key, field.default or "")

    await database.update_instance_config(instance_id, json.dumps(new_config))

    if driver:
        try:
            driver.write_config_file(inst["install_path"], new_config)
        except Exception as e:
            return HTMLResponse(
                f'<span class="text-yellow-400 text-xs">Saved to DB, but could not write config file: {e}</span>'
            )

    return HTMLResponse(
        '<span class="text-emerald-400 text-xs">Configuration saved successfully.</span>'
    )


# ── Backups ───────────────────────────────────────────────────────────────────

@router.post("/{instance_id}/backup", response_class=HTMLResponse)
async def create_server_backup(
    request: Request, instance_id: int, user=Depends(get_current_user)
):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    try:
        await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)
    except server_service.Refused as exc:   # the files are changing under SteamCMD
        return _refused(exc)

    paths = driver.get_backup_paths(inst["install_path"]) if driver else [inst["install_path"]]
    backup_dir = _cfg(request)["paths"]["backups"]

    try:
        meta = await create_backup(inst["name"], paths, backup_dir, inst["install_path"])
    except Exception as e:
        from html import escape
        return HTMLResponse(f'<span class="text-red-400 text-xs">Backup failed: {escape(str(e))}</span>')

    backup_id = await database.create_backup_record(
        instance_id, meta["filename"], meta["path"], meta["size_bytes"]
    )
    return HTMLResponse(backup_row_html(instance_id, backup_id, meta["filename"], meta["size_bytes"]))


# ── Delete server ─────────────────────────────────────────────────────────────

@router.delete("/{instance_id}", response_class=HTMLResponse)
async def delete_server(instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    try:
        await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)
    except server_service.Refused as exc:
        return _refused(exc)
    await _row(inst, get_driver(inst["driver_name"]))
    await asyncio.to_thread(game_runs.stop, instance_id)
    await database.delete_instance(instance_id)
    return RedirectResponse(url="/", status_code=303)

