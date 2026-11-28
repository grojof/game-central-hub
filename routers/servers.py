import asyncio
import json
import logging
import subprocess
import threading
from functools import partial
from pathlib import Path

from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates

import database
from auth_utils import get_current_user
from core.process_manager import process_manager
from core.backup_manager import create_backup
from routers.backups import backup_row_html, list_import_candidates
from core.driver_loader import get_driver, list_drivers
from core.steamcmd_manager import detect_steamcmd

# Simple per-instance install state tracker
# {"status": "running"|"done"|"error", "step": str, "detail": str}
_install_state: dict[int, dict] = {}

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
    stats = process_manager.get_stats(instance_id)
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
            "config": config,
            "config_schema": schema,
            "backups": backups,
            "user": user,
            "install_id": process_manager.install_id(instance_id),
            "steamcmd_default_dir": _steamcmd_default_dir(_cfg(request)),
            "has_mods": driver is not None and hasattr(driver, "list_mods"),
            "import_candidates": list_import_candidates(backup_dir),
            "import_dir": str(Path(backup_dir) / "import"),
        },
    )


# ── Controls fragment (polling) ──────────────────────────────────────────────

@router.get("/{instance_id}/controls", response_class=HTMLResponse)
async def server_controls(instance_id: int, user=Depends(get_current_user)):
    inst = await database.get_instance(instance_id)
    driver = get_driver(inst["driver_name"]) if inst else None
    running = process_manager.is_running(instance_id)
    return HTMLResponse(_controls_fragment(instance_id, running, inst, driver))


# ── Process control ───────────────────────────────────────────────────────────

@router.post("/{instance_id}/start", response_class=HTMLResponse)
async def start_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        return HTMLResponse('<span class="text-red-400">Driver not found</span>', status_code=400)

    config = json.loads(inst["config_json"] or "{}")
    try:
        cmd = driver.get_start_command(inst["install_path"], config)
    except (ValueError, FileNotFoundError) as e:
        return HTMLResponse(f'<span class="text-red-400">{e}</span>', status_code=400)

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, driver.pre_start, inst["install_path"])

    log_path = driver.get_log_path(inst["install_path"])
    ok = await process_manager.start(
        instance_id,
        cmd,
        inst["install_path"],
        log_path=log_path,
        tail_interval=0.75,
        capture_stdout=driver.uses_stdout(),
    )
    running = ok or process_manager.is_running(instance_id)
    return HTMLResponse(_controls_fragment(instance_id, running, inst, driver))


@router.post("/{instance_id}/stop", response_class=HTMLResponse)
async def stop_server(instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    await process_manager.stop(instance_id)
    return HTMLResponse(_controls_fragment(instance_id, False, inst, driver))


@router.post("/{instance_id}/restart", response_class=HTMLResponse)
async def restart_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        return HTMLResponse('<span class="text-red-400">Driver not found</span>', status_code=400)

    config = json.loads(inst["config_json"] or "{}")
    try:
        cmd = driver.get_start_command(inst["install_path"], config)
    except (ValueError, FileNotFoundError) as e:
        from html import escape
        return HTMLResponse(f'<span class="text-red-400">{escape(str(e))}</span>', status_code=400)

    # Same sequence as start_server: stop, then pre_start (lock cleanup,
    # DLLs, firewall rules) before launching again.
    loop = asyncio.get_running_loop()
    await process_manager.stop(instance_id)
    await asyncio.sleep(1)
    await loop.run_in_executor(None, driver.pre_start, inst["install_path"])
    ok = await process_manager.start(
        instance_id,
        cmd,
        inst["install_path"],
        log_path=driver.get_log_path(inst["install_path"]),
        tail_interval=0.75,
        capture_stdout=driver.uses_stdout(),
    )
    running = ok or process_manager.is_running(instance_id)
    return HTMLResponse(_controls_fragment(instance_id, running, inst, driver))


def _status_dot(running: bool) -> str:
    if running:
        return (
            '<span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse inline-block"></span>'
            '<span class="text-emerald-400 text-xs font-medium ml-1">Online</span>'
            '<span class="hidden" data-running="1"></span>'
        )
    return (
        '<span class="w-2 h-2 rounded-full bg-slate-600 inline-block"></span>'
        '<span class="text-slate-500 text-xs font-medium ml-1">Offline</span>'
        '<span class="hidden" data-running="0"></span>'
    )


def _controls_fragment(_instance_id, running: bool, _inst=None, _driver=None) -> str:
    return _status_dot(running)




# ── Install / Update via SteamCMD ─────────────────────────────────────────────

def _run_install(
    cmd: list[str],
    cwd: str,
    instance_id: int,
    loop: asyncio.AbstractEventLoop,
):
    """Blocking install runner — called via run_in_executor."""
    _install_state[instance_id] = {
        "status": "running",
        "step": "Descargando e instalando archivos...",
        "detail": "",
    }
    last_lines: list[str] = []
    timeout_sec = 60 * 30

    quit_sent = {"value": False}
    install_log_id = process_manager.install_id(instance_id)

    process_manager.publish_log(
        install_log_id,
        "[SteamCMD] Iniciando instalacion...",
        loop=loop,
    )

    def _send_quit(proc: subprocess.Popen):
        if quit_sent["value"]:
            return
        if not proc.stdin:
            return
        try:
            proc.stdin.write("quit\n")
            proc.stdin.flush()
            quit_sent["value"] = True
        except Exception:
            pass

    def _stream_output(proc: subprocess.Popen):
        if not proc.stdout:
            return
        for raw in proc.stdout:
            line = raw.strip()
            if line:
                last_lines.append(line)
                if len(last_lines) > 25:
                    last_lines.pop(0)
                _install_state[instance_id] = {
                    "status": "running",
                    "step": "Descargando e instalando archivos...",
                    "detail": line,
                }
                logger.info("SteamCMD[%s]: %s", instance_id, line)
                process_manager.publish_log(install_log_id, line, loop=loop)
                lower = line.lower()
                if "type 'quit' to exit" in lower or line.strip().startswith("Steam>"):
                    _send_quit(proc)

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )

        reader = threading.Thread(target=_stream_output, args=(proc,), daemon=True)
        reader.start()

        rc = proc.wait(timeout=timeout_sec)
        if rc == 0:
            _install_state[instance_id] = {
                "status": "done",
                "step": "Instalacion completada correctamente.",
            }
            process_manager.publish_log(
                install_log_id,
                "[SteamCMD] Instalacion completada.",
                loop=loop,
            )
        else:
            output = "\n".join(last_lines).strip()[-2000:]
            _install_state[instance_id] = {
                "status": "error",
                "step": "Error durante la instalacion.",
                "detail": output,
            }
            process_manager.publish_log(
                install_log_id,
                "[SteamCMD] Error durante la instalacion.",
                loop=loop,
            )
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        output = "\n".join(last_lines).strip()[-2000:]
        _install_state[instance_id] = {
            "status": "error",
            "step": "Tiempo de espera agotado durante la instalacion.",
            "detail": output,
        }
        process_manager.publish_log(
            install_log_id,
            "[SteamCMD] Tiempo de espera agotado durante la instalacion.",
            loop=loop,
        )
    except Exception as e:
        _install_state[instance_id] = {
            "status": "error",
            "step": "Error inesperado.",
            "detail": str(e),
        }
        process_manager.publish_log(
            install_log_id,
            f"[SteamCMD] Error inesperado: {e}",
            loop=loop,
        )


@router.post("/{instance_id}/install", response_class=HTMLResponse)
async def install_server(request: Request, instance_id: int, user=Depends(get_current_user)):
    inst = await _get_instance_or_404(instance_id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        return HTMLResponse('<p class="text-red-400 text-xs">Driver no encontrado.</p>', status_code=400)

    status = detect_steamcmd(_cfg(request), include_version=False)
    if not status["detected"]:
        return HTMLResponse(
            f'<p class="text-red-400 text-xs">{status["message"]}</p>', status_code=400
        )

    steamcmd_path = Path(status["path"])
    if not steamcmd_path.exists():
        return HTMLResponse(
            '<p class="text-red-400 text-xs">SteamCMD no encontrado en la ruta configurada.</p>',
            status_code=400,
        )
    if not steamcmd_path.is_file():
        return HTMLResponse(
            '<p class="text-red-400 text-xs">Ruta de SteamCMD invalida.</p>',
            status_code=400,
        )

    cmd = driver.get_install_command(str(steamcmd_path), inst["install_path"])
    if not cmd:
        return HTMLResponse('<p class="text-yellow-400 text-xs">Este driver no tiene instalación automática.</p>')

    # Stop the server if running before updating
    if process_manager.is_running(instance_id):
        await process_manager.stop(instance_id)

    Path(inst["install_path"]).mkdir(parents=True, exist_ok=True)

    # Clean stale locks (e.g. RocksDB) before SteamCMD overwrites files
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, driver.pre_update, inst["install_path"])

    _install_state[instance_id] = {"status": "running", "step": "Iniciando SteamCMD..."}

    cwd = str(steamcmd_path.parent)
    loop = asyncio.get_running_loop()
    asyncio.ensure_future(loop.run_in_executor(None, _run_install, cmd, cwd, instance_id, loop))
    html = _progress_html("running", "Iniciando SteamCMD...")
    return HTMLResponse(_install_progress_fragment(instance_id, html, polling=True))


@router.get("/{instance_id}/install/status", response_class=HTMLResponse)
async def install_status(instance_id: int, user=Depends(get_current_user)):
    state = _install_state.get(instance_id, {"status": "idle", "step": "Sin instalación activa."})
    html = _progress_html(state["status"], state["step"], state.get("detail", ""))
    polling = state["status"] not in ("done", "error")
    headers = {"HX-Stop-Polling": "true"} if not polling else None
    if not polling:
        _install_state.pop(instance_id, None)
    return HTMLResponse(
        _install_progress_fragment(instance_id, html, polling=polling),
        headers=headers,
    )


def _progress_html(status: str, step: str, detail: str = "") -> str:
    if status == "running":
        return (
            f'<div class="text-xs text-slate-300">'
            f'<div class="flex items-center gap-2">'
            f'<span class="w-3 h-3 rounded-full border-2 border-sky-400 border-t-transparent animate-spin inline-block"></span>'
            f'<span>{step}</span>'
            f'</div>'
            f'</div>'
        )
    if status == "done":
        return (
            f'<div class="flex items-center gap-2 text-xs text-emerald-400">'
            f'<span>✓</span><span>{step}</span>'
            f'</div>'
        )
    # error
    return (
        f'<div class="text-xs text-red-400">'
        f'<div class="flex items-center gap-2"><span>✗</span><span>{step}</span></div>'
        f'</div>'
    )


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
    await process_manager.stop(instance_id)
    await database.delete_instance(instance_id)
    return RedirectResponse(url="/", status_code=303)

