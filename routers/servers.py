import asyncio
import os
import json
import logging
import subprocess
import threading
from functools import partial
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import Response, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from core import connection, console, driver_texts, guide, process_stats, tail
from drivers.base import Connection, format_ports, parse_ports
from core import i18n
from core.server_service import Refused
from core.web import request_language, templates

import database
from auth_utils import get_current_user
from routers.backups import backup_row_html, list_import_candidates
from core.driver_loader import get_driver, list_drivers
from core.steamcmd_manager import detect_steamcmd
import time
from html import escape

from core import firewall, game_runs, game_updates, jobs, messages, scheduler, server_service, steamcmd_job

router = APIRouter()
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
        raise Refused(messages.message("server.not_found"), status=404)
    return inst


def _driver_of(inst: dict):
    """The server's game driver, or a refusal when this panel version does not have it."""
    driver = get_driver(inst["driver_name"])
    if not driver:
        raise Refused(messages.message("server.driver_missing", driver=inst["driver_name"]))
    return driver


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
        schema = driver_texts.fields(request_language(request), driver)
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
            "crash_reason": messages.render(row.get("last_reason"), request_language(request))
                            if row.get("last_reason") else "",
            "install_fragment": await _install_fragment_for(request, instance_id),
            "controls": await asyncio.to_thread(_controls_fragment, request, row),
            "console_sources": console.sources(driver, inst["install_path"]),
            "connect": _connect_view(request, inst, driver, config),
            "guide": guide.steps(driver, inst, row, _connection_of(inst, driver, config)),
            "config": config,
            "config_schema": schema,
            "maintenance": _maintenance_view(request, inst),
            "game_update": _game_update_view(request, inst, driver),
            "backups": backups,
            "user": user,
            "steamcmd_default_dir": _steamcmd_default_dir(_cfg(request)),
            "has_mods": driver is not None and hasattr(driver, "list_mods"),
            "import_candidates": list_import_candidates(backup_dir),
            "import_dir": str(Path(backup_dir) / "import"),
        },
    )


def _connection_of(inst: dict, driver, config: dict) -> Connection:
    return driver.get_connection(inst["install_path"], config) if driver else Connection()


def _connect_view(request: Request, inst: dict, driver, config: dict) -> dict:
    """The "How to connect" block's data (spec server-connection)."""
    cfg = _cfg(request)
    app_cfg = cfg["app"]
    view = connection.view(_connection_of(inst, driver, config),
                           connection.local_addresses(app_cfg.get("host")), app_cfg.get("public_address"))
    view["firewall_managed"] = firewall.managed(cfg)
    return view


@router.post("/{instance_id}/guide/ports", response_class=HTMLResponse)
async def confirm_ports(request: Request, instance_id: int, user=Depends(get_current_user)):
    """The operator says the ports are forwarded on the router (the panel cannot check it)."""
    inst = await _get_instance_or_404(instance_id)
    await database.confirm_ports(instance_id)
    inst = await database.get_instance(instance_id)
    driver = get_driver(inst["driver_name"])
    config = json.loads(inst["config_json"] or "{}")
    row = await _row(inst, driver)
    steps = guide.steps(driver, inst, row, _connection_of(inst, driver, config))
    if steps is None:
        return HTMLResponse("")
    return templates.TemplateResponse(request, "partials/guide.html", context={"guide": steps, "server": inst})


# ── Controls fragment (polling) ──────────────────────────────────────────────

ACTIVE_STATES = ("starting", "running", "stopping")


async def _row(inst: dict, driver) -> dict:
    return await asyncio.to_thread(server_service.runtime_row, inst, driver)


@router.get("/{instance_id}/controls", response_class=HTMLResponse)
async def server_controls(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    row = await _row(inst, get_driver(inst["driver_name"]))
    return HTMLResponse(_controls_fragment(request, row))


# ── Process control ───────────────────────────────────────────────────────────

def _start(request: Request, inst: dict, driver) -> dict:
    return server_service.start(inst, driver, _cfg(request))


@router.post("/{instance_id}/start", response_class=HTMLResponse)
async def start_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = _driver_of(inst)
    row = await asyncio.to_thread(_start, request, inst, driver)        # StartRefused: 409 alert
    return HTMLResponse(_controls_fragment(request, row))


@router.post("/{instance_id}/stop", response_class=HTMLResponse)
async def stop_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    await _row(inst, driver)
    row = await asyncio.to_thread(game_runs.stop, instance_id, _grace_of(driver))
    return HTMLResponse(_controls_fragment(request, row))


def _grace_of(driver) -> float:
    """Seconds the game gets to close by itself when stopped (spec server-lifecycle)."""
    return getattr(driver, "stop_grace_s", None) or game_runs.DEFAULT_GRACE_S


def _restart(request: Request, inst: dict, driver) -> dict:
    server_service.ensure_no_active_job(inst["id"])
    grace = _grace_of(driver)
    game_runs.stop(inst["id"], grace)
    deadline = time.monotonic() + grace + 15     # the game's time to close, then the forced end
    while server_service.runtime_row(inst, driver)["state"] in ACTIVE_STATES:
        if time.monotonic() > deadline:
            raise server_service.Refused(messages.message("server.restart.not_stopped"))
        time.sleep(0.25)
    return _start(request, inst, driver)


@router.post("/{instance_id}/restart", response_class=HTMLResponse)
async def restart_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = _driver_of(inst)
    row = await asyncio.to_thread(_restart, request, inst, driver)
    return HTMLResponse(_controls_fragment(request, row))


def _controls_fragment(request: Request, row: dict) -> str:
    """The polled status (partials/server_controls.html); its ``data-running`` and ``data-busy``
    markers tell the page's script which buttons the state allows."""
    state = row["state"]
    lang = request_language(request)
    reason = None
    if state == "crashed" and row.get("last_reason"):
        reason = messages.render(row["last_reason"], lang)
    # The last start's notice, e.g. the firewall could not be opened (spec game-firewall).
    notice = messages.render(row["notice"], lang) if row.get("notice") else None
    # The last automatic restart, or that it gave up (spec server-lifecycle "Automatic restart").
    note = row.get("restart_note")
    restart = {"text": messages.render(note, lang), "gave_up": note["key"] == "restart.gave_up"} if note else None
    return templates.get_template("partials/server_controls.html").render(
        request=request, live={"id": row["server_id"], "state": state, "figures": process_stats.figures(row)},
        reason=reason, notice=notice, restart=restart, running=state in ACTIVE_STATES, busy=state == "installing")


# ── Install / Update / Repair via SteamCMD (jobs) ─────────────────────────────

_job_tasks: set[asyncio.Task] = set()


def steamcmd_command(steamcmd_path: Path) -> list[str]:
    """The command that runs SteamCMD (tests replace it with the recorded-output fake)."""
    return [str(steamcmd_path)]


@router.post("/{instance_id}/install", response_class=HTMLResponse)
async def install_server(request: Request, instance_id: int, kind: str | None = Form(None),
                         user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = _driver_of(inst)
    if kind is not None and kind not in server_service.JOB_KINDS:
        raise Refused(messages.message("server.install.bad_kind"), status=422)
    if getattr(driver, "steam_app_id", None) is None:
        raise Refused(messages.message("server.install.not_supported"))
    await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)

    status = detect_steamcmd(_cfg(request), include_version=False)
    steamcmd_path = Path(status["path"]) if status["detected"] else None
    if steamcmd_path is None or not steamcmd_path.is_file():
        raise Refused(messages.message("steamcmd.not_detected"))

    data_dir = _cfg(request)["paths"]["data"]
    job, install_request = await asyncio.to_thread(
        server_service.prepare_install, inst, driver, kind, steamcmd_command(steamcmd_path),
        steamcmd_path.parent, data_dir)

    task = asyncio.create_task(asyncio.to_thread(steamcmd_job.run_install_job, job["id"], install_request))
    _job_tasks.add(task)
    task.add_done_callback(_job_tasks.discard)
    return HTMLResponse(_install_progress(request, instance_id, job, polling=True))


@router.get("/{instance_id}/install/status", response_class=HTMLResponse)
async def install_status(request: Request, instance_id: int, user=Depends(get_current_user)):
    active = await asyncio.to_thread(jobs.active_job, instance_id)
    job = active or await asyncio.to_thread(jobs.last_job, instance_id)
    return HTMLResponse(_install_progress(request, instance_id, job, polling=active is not None))


@router.post("/{instance_id}/install/cancel", response_class=HTMLResponse)
async def cancel_install(request: Request, instance_id: int, user=Depends(get_current_user)):
    lang = request_language(request)
    active = await asyncio.to_thread(jobs.active_job, instance_id)
    if active is None:
        return HTMLResponse(_install_progress(request, instance_id, note=i18n.t(lang, "job.cancel.nothing")))
    if not jobs.request_cancel(active["id"]):
        raise Refused(messages.message("job.cancel.not_here"))
    return HTMLResponse(_install_progress(request, instance_id, polling=True,
                                          note=i18n.t(lang, "job.cancel.requested"), note_tone="warn"))


def _job_view(instance_id: int, job: dict, lang: str) -> dict:
    """What partials/install_progress.html shows of a job."""
    active = job["status"] in ("queued", "running")
    phase = job.get("phase") or "starting"
    return {
        "status": job["status"],
        "active": active,
        "phase": i18n.t(lang, f"job.phase.{phase}") if phase in steamcmd_job.PHASES else phase,
        "progress": job.get("progress"),
        "result": "" if active else messages.render(job.get("result"), lang),
        "log_href": f"/servers/{instance_id}/jobs/{job['id']}/log" if job.get("log_path") and not active else None,
    }


def _install_progress(request: Request, instance_id: int, job: dict | None = None, polling: bool = False,
                      note: str | None = None, note_tone: str | None = None) -> str:
    view = _job_view(instance_id, job, request_language(request)) if job else None
    return templates.get_template("partials/install_progress.html").render(
        request=request, server_id=instance_id, job=view, polling=polling, note=note, note_tone=note_tone)


async def _install_fragment_for(request: Request, instance_id: int) -> str:
    """What the install area shows when the page loads: the active job or the last one. The page's
    live stream updates it; it polls by itself only when fetched by the fallback (/install/status)."""
    active = await asyncio.to_thread(jobs.active_job, instance_id)
    job = active or await asyncio.to_thread(jobs.last_job, instance_id)
    if job is None:
        return ""
    return _install_progress(request, instance_id, job, polling=False)


def _existing(path: Path | None) -> Path | None:
    return path if path is not None and path.is_file() else None


def _snapshot_response(path: Path, filename: str | None = None) -> StreamingResponse:
    """The file as it is now, sent in blocks without loading it (a log still being written grows
    after its length is sent, so exactly the starting size is sent). Refused with the reason if the
    game keeps the file locked against reading (design D8)."""
    try:
        handle = open(path, "rb")
    except PermissionError:
        raise Refused(messages.message("console.locked"), status=409) from None
    except OSError:
        raise Refused(messages.message("server.log.not_found"), status=404) from None
    size = os.fstat(handle.fileno()).st_size

    def blocks():
        try:
            left = size
            while left > 0:
                data = handle.read(min(tail.BLOCK, left))
                if not data:
                    break
                left -= len(data)
                yield data
        finally:
            handle.close()

    headers = {"Content-Length": str(size), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if filename:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return StreamingResponse(blocks(), media_type="text/plain; charset=utf-8", headers=headers)


@router.get("/{instance_id}/console/download")
async def console_download(request: Request, instance_id: int, source: str | None = None,
                           user=Depends(get_current_user)):
    """The game log or the captured console output, as a file (spec server-console)."""
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    try:
        chosen = console.choose(source, driver, inst["install_path"])
    except console.UnknownSource:
        raise Refused(messages.message("console.unknown_source"), status=422) from None
    row = await _row(inst, driver)
    path = _existing(console.path_of(chosen, inst, driver, row, _cfg(request)["paths"]["data"]))
    if path is None:
        raise Refused(messages.message("console.not_yet"), status=404)
    label = "game-log" if chosen == console.GAME else "console"
    return _snapshot_response(path, console.download_name(inst, label, path))


@router.get("/{instance_id}/runs/latest")
async def latest_run_log(request: Request, instance_id: int, download: bool = False,
                         user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    row = await _row(inst, get_driver(inst["driver_name"]))
    folder = Path(_cfg(request)["paths"]["data"]) / "runs" / str(instance_id)
    path = _existing(console.inside(row.get("run_log"), folder))
    if path is None:
        raise Refused(messages.message("server.log.not_found"), status=404)
    return _snapshot_response(path, console.download_name(inst, "run", path) if download else None)


@router.get("/{instance_id}/jobs/{job_id}/log")
async def job_log(request: Request, instance_id: int, job_id: int, download: bool = False,
                  user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    job = await asyncio.to_thread(jobs.get_job, job_id)
    path = None
    if job and job["server_id"] == instance_id:
        path = _existing(console.inside(job.get("log_path"), Path(_cfg(request)["paths"]["data"]) / "jobs"))
    if path is None:
        raise Refused(messages.message("server.log.not_found"), status=404)
    return _snapshot_response(path, console.download_name(inst, f"job-{job_id}", path) if download else None)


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
    if not mod_id.isdigit():   # Workshop IDs are numbers: never hand anything else to SteamCMD
        raise messages.MessageError(messages.message("game.mods.bad_id", id=mod_id))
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
    inst = await _get_instance_or_404(instance_id)
    await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)   # one SteamCMD at a time
    driver = _driver_of(inst)
    if not hasattr(driver, "get_workshop_download_command"):
        raise Refused(messages.message("game.mods.not_supported"))
    mod_id = str(body.get("mod_id") or "").strip()
    if not mod_id:
        raise Refused(messages.message("game.mods.id_missing"), status=422)

    status = detect_steamcmd(_cfg(request), include_version=False)
    if not status["detected"]:
        raise Refused(messages.message("steamcmd.not_detected"))

    loop = asyncio.get_running_loop()
    try:
        # A MessageError (bad id, nothing downloaded) is answered by the shared handler (422).
        info = await loop.run_in_executor(
            None, _download_and_install_mod, driver, inst["install_path"], status["path"], mod_id
        )
    except subprocess.TimeoutExpired as exc:
        raise Refused(messages.message("game.mods.timeout", minutes=10), status=504) from exc
    return JSONResponse({"ok": True, "mod_id": mod_id, "mod": info})


@router.delete("/{instance_id}/mods/{mod_id}")
async def remove_mod(instance_id: int, mod_id: str, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = _driver_of(inst)
    if not hasattr(driver, "remove_mod"):
        raise Refused(messages.message("game.mods.not_supported"))
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, driver.remove_mod, inst["install_path"], mod_id)
    return JSONResponse({"ok": True, "mod_id": mod_id})


# ── Log viewer ───────────────────────────────────────────────────────────────

@router.get("/{instance_id}/logs", response_class=HTMLResponse)
async def server_logs(request: Request, instance_id: int, source: str | None = None, lines: str | None = None,
                      user=Depends(get_current_user)):
    """Load log: the last lines of the game log or of the captured console output, read from the
    end of the file (spec server-console)."""
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    try:
        chosen = console.choose(source, driver, inst["install_path"])
    except console.UnknownSource:
        raise Refused(messages.message("console.unknown_source"), status=422) from None
    row = await _row(inst, driver)
    path = console.path_of(chosen, inst, driver, row, _cfg(request)["paths"]["data"])
    try:
        result = await asyncio.to_thread(tail.last_lines, path, console.lines_wanted(lines)) if path else None
    except OSError as exc:
        raise Refused(messages.message("server.log.read_failed", reason=str(exc)), status=500) from exc
    return templates.TemplateResponse(request, "partials/console_lines.html", context={"result": result})


# ── Config ────────────────────────────────────────────────────────────────────

def _number(raw: str) -> int | float:
    """A number typed in a form: integers stay integers, decimals accept a point or a comma."""
    text = raw.strip().replace(",", ".")
    value = float(text)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(raw)
    return int(value) if value.is_integer() and "." not in text else value


def _config_from_form(form, schema, previous: dict, driver, lang: str) -> tuple[dict, list]:
    """The new configuration and the problems found (spec panel-ui "Invalid configuration value")."""
    new_config: dict = {}
    errors: list = []

    def label(field) -> str:
        return driver_texts.text(lang, f"{driver_texts.field_key(driver, field.key)}.label", field.label)

    for field in schema:
        raw = form.get(field.key)
        if field.type == "password":
            new_config[field.key] = raw or previous.get(field.key, "")
        elif field.type == "checkbox":
            new_config[field.key] = field.key in form
        elif field.type == "number":
            if raw is None or not str(raw).strip():
                new_config[field.key] = field.default
            else:
                try:
                    new_config[field.key] = _number(str(raw))
                except ValueError:
                    errors.append(messages.message("server.config.invalid_number", field=label(field)))
        elif field.type == "ports":
            try:
                new_config[field.key] = format_ports(parse_ports(str(raw or "")))
            except ValueError:
                errors.append(messages.message("server.config.invalid_ports", field=label(field)))
        elif field.type == "select":
            choices = [value for value, _ in field.options]
            if raw is None or raw == "":
                new_config[field.key] = field.default if field.default is not None else (choices[0] if choices else "")
            elif raw in choices:
                new_config[field.key] = raw
            else:
                errors.append(messages.message("server.config.invalid_choice", field=label(field)))
        else:
            value = raw if raw is not None else (field.default or "")
            if field.required and not str(value).strip():
                errors.append(messages.message("server.config.required", field=label(field)))
            new_config[field.key] = value
    return new_config, errors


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
    # Fields the game itself removes from its file come from the saved copy (driver.panel_kept_fields).
    saved: dict = json.loads(inst["config_json"] or "{}")
    previous = saved
    if driver:
        disk_cfg = driver.read_config_file(inst["install_path"])
        if disk_cfg:
            kept = {name: saved[name] for name in driver.panel_kept_fields if name in saved and name not in disk_cfg}
            previous = {**disk_cfg, **kept}

    new_config, errors = _config_from_form(form, schema, previous, driver, request_language(request))
    if errors:   # nothing is saved: the operator fixes the field and saves again
        raise Refused(errors[0], status=422, details=errors[1:])

    if driver:
        try:
            driver.write_config_file(inst["install_path"], new_config)
        except messages.MessageError as exc:        # e.g. the game's file is unreadable: fix it first
            raise Refused(exc.message) from exc
        except OSError as exc:
            raise Refused(messages.message("server.config.file_not_written", reason=str(exc)), status=500) from exc
    await database.update_instance_config(instance_id, json.dumps(new_config))

    return HTMLResponse(
        f'<span class="text-ok text-xs">{escape(i18n.t(request_language(request), "server.config.saved"))}</span>'
    )


# ── Game updates (change game-updates-and-disk D3) ───────────────────────────

def _game_update_view(request: Request, inst: dict, driver) -> dict | None:
    """The server page's game update line; None for a server without a Steam app."""
    found = game_updates.view(inst, driver)
    if found is None:
        return None
    lang = request_language(request)
    return {**found, "error_text": messages.render(found["error"], lang) if found["error"] else None}


@router.post("/{instance_id}/game-update/check", response_class=HTMLResponse)
async def game_update_check(request: Request, instance_id: int, user=Depends(get_current_user)):
    """Check now (spec game-updates): refused while any SteamCMD job runs."""
    inst = await _get_instance_or_404(instance_id)
    driver = _driver_of(inst)
    if await asyncio.to_thread(jobs.active_jobs):
        raise Refused(messages.message("server.game_update.busy"))
    await asyncio.to_thread(game_updates.check, inst, _cfg(request), driver)
    inst = await database.get_instance(instance_id)
    return templates.TemplateResponse(request, "partials/game_update.html",
                                      context={"server": inst, "game_update": _game_update_view(request, inst, driver)})


# ── Maintenance (change unattended-servers D7) ───────────────────────────────

def _maintenance_view(request: Request, inst: dict, saved: bool = False) -> dict:
    """What the Maintenance card shows: the settings, the next run and the last result."""
    lang = request_language(request)
    nxt = scheduler.next_run(inst, datetime.now())
    result = messages.loads(inst.get("last_maintenance_result"))
    driver = get_driver(inst["driver_name"])
    return {"auto_restart": bool(inst.get("auto_restart")), "enabled": bool(inst.get("maintenance_enabled")),
            "steam": bool(getattr(driver, "steam_app_id", None)), "auto_update_game": bool(inst.get("auto_update_game")),
            "time": inst.get("maintenance_time") or "05:00", "keep": inst.get("keep_auto_backups") or 7,
            "next": i18n.fmt_datetime(lang, nxt.astimezone().isoformat()) if nxt else None,
            "next_iso": nxt.astimezone().isoformat(timespec="minutes") if nxt else None,
            "last": messages.render(result, lang) if result else None, "saved": saved}


def _keep_count(text: str) -> int | None:
    try:
        value = int(text.strip())
    except (AttributeError, ValueError):
        return None
    return value if 1 <= value <= 100 else None


@router.post("/{instance_id}/maintenance", response_class=HTMLResponse)
async def save_maintenance(request: Request, instance_id: int, user=Depends(get_current_user)):
    """Automatic restart and the nightly maintenance of a server (spec server-maintenance)."""
    inst = await _get_instance_or_404(instance_id)
    form = await request.form()
    time_text = str(form.get("maintenance_time", "")).strip()
    parsed = scheduler.parse_time(time_text)
    if parsed is None:
        raise Refused(messages.message("server.maintenance.invalid_time"), status=422)
    keep = _keep_count(str(form.get("keep_auto_backups", "")))
    if keep is None:
        raise Refused(messages.message("server.maintenance.invalid_keep"), status=422)
    values = {"auto_restart": 1 if "auto_restart" in form else 0,
              "maintenance_enabled": 1 if "maintenance_enabled" in form else 0,
              "maintenance_time": f"{parsed[0]:02d}:{parsed[1]:02d}", "keep_auto_backups": keep}
    if getattr(get_driver(inst["driver_name"]), "steam_app_id", None):   # only Steam games have updates
        values["auto_update_game"] = 1 if "auto_update_game" in form else 0
    values["last_maintenance_at"] = scheduler.settled({**inst, **values}, datetime.now())
    await asyncio.to_thread(database.update_instance_settings_sync, instance_id, **values)
    inst = await database.get_instance(instance_id)
    return templates.TemplateResponse(request, "partials/maintenance.html",
                                      context={"server": inst, "maintenance": _maintenance_view(request, inst, saved=True)})


# ── Backups ───────────────────────────────────────────────────────────────────

@router.post("/{instance_id}/backup", response_class=HTMLResponse)
async def create_server_backup(
    request: Request, instance_id: int, user=Depends(get_current_user)
):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    # Refused while SteamCMD writes the files, or if the ZIP cannot be written.
    meta = await asyncio.to_thread(server_service.create_backup, inst, driver, _cfg(request))
    return HTMLResponse(backup_row_html(request, instance_id, meta["id"], meta["filename"], meta["size_bytes"]))


# ── Delete server ─────────────────────────────────────────────────────────────

@router.delete("/{instance_id}", response_class=HTMLResponse)
async def delete_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)
    await _row(inst, get_driver(inst["driver_name"]))
    await asyncio.to_thread(lambda: game_runs.stop(instance_id, force=True))   # no need to save
    await database.delete_instance(instance_id)
    if firewall.managed(_cfg(request)):
        # Spec game-firewall "Rules are removed with the server": a failure never keeps the server.
        if not await asyncio.to_thread(firewall.remove, instance_id):
            logger.warning("Firewall rules %s / %s of the deleted server could not be removed",
                           firewall.rule_name(instance_id, "UDP"), firewall.rule_name(instance_id, "TCP"))
    if request.headers.get("hx-request") == "true":    # the page goes to the dashboard by itself
        return Response(status_code=204, headers={"HX-Redirect": "/"})
    return RedirectResponse(url="/", status_code=303)

