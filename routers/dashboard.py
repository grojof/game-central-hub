import asyncio
import json
from functools import partial

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from core.web import request_language, templates

import database
from auth_utils import get_current_user
from core.config import ConfigError, save_config
from core import connection, disk, game_updates, messages, process_stats, server_service
from drivers.base import Connection
from core.server_service import Refused
from core.driver_loader import get_driver
from core.steamcmd_manager import detect_steamcmd, install_steamcmd

router = APIRouter()


def _connect(inst: dict, local: list[str], public: str | None) -> dict:
    driver = get_driver(inst["driver_name"])
    config = json.loads(inst["config_json"] or "{}")
    details = driver.get_connection(inst["install_path"], config) if driver else Connection()
    return connection.view(details, local, public)


def _live(inst: dict) -> dict:
    """What a server card shows and refreshes: state and, while the game runs, its CPU and memory."""
    row = server_service.runtime_row(inst, get_driver(inst["driver_name"]))
    return {"id": inst["id"], "state": row["state"], "figures": process_stats.figures(row)}


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, user=Depends(get_current_user)):
    instances = await database.list_instances()
    app_cfg = request.app.state.config["app"]
    local = await asyncio.to_thread(connection.local_addresses, app_cfg.get("host"))
    servers = []
    for inst in instances:
        live = await asyncio.to_thread(_live, inst)
        game = await asyncio.to_thread(game_updates.view, inst, get_driver(inst["driver_name"]))
        servers.append({**inst, "live": live, "running": live["state"] in ("starting", "running", "stopping"),
                        "connect": await asyncio.to_thread(_connect, inst, local[:1], app_cfg.get("public_address")),
                        "game_update": game if game and game["pending"] else None})
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        context={"servers": servers, "user": user, "running_count": sum(1 for s in servers if s["running"]),
                 "low_disks": await asyncio.to_thread(disk.low, request.app.state.config)},
    )


@router.get("/api/stats/{instance_id}", response_class=HTMLResponse)
async def server_stats(instance_id: int, request: Request, user=Depends(get_current_user)):
    """The live part of a server card, for the dashboard's poll."""
    inst = await database.get_instance(instance_id)
    if not inst:
        raise Refused(messages.message("server.not_found"), status=404)
    live = await asyncio.to_thread(_live, inst)
    return templates.TemplateResponse(request, "partials/server_live.html", context={"live": live})


@router.get("/api/steamcmd/status")
async def steamcmd_status(request: Request, user=Depends(get_current_user)):
    # include_version=False: only filesystem checks, no subprocess call → non-blocking
    loop = asyncio.get_running_loop()
    status = await loop.run_in_executor(
        None, detect_steamcmd, request.app.state.config, False
    )
    return JSONResponse(_shown(status, request_language(request)))


@router.post("/api/steamcmd/install")
async def steamcmd_install(request: Request, user=Depends(get_current_user)):
    install_dir = None
    try:
        payload = await request.json()
        install_dir = payload.get("install_path") if isinstance(payload, dict) else None
    except Exception:
        form = await request.form()
        install_dir = form.get("install_path") if form else None

    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        None, partial(install_steamcmd, request.app.state.config, install_dir)
    )
    if result.get("ok"):
        try:
            save_config(request.app.state.config, request.app.state.config_path)
        except ConfigError as exc:
            result = {**result, "ok": False, "message": messages.message("steamcmd.path_not_saved"),
                      "error": messages.render(exc.message, request_language(request)) if exc.message else str(exc)}
            return JSONResponse(_shown(result, request_language(request)), status_code=500)
    status_code = 200 if result.get("ok") else 400
    return JSONResponse(_shown(result, request_language(request)), status_code=status_code)


def _shown(result: dict, lang: str) -> dict:
    """A SteamCMD manager result with its messages rendered in ``lang`` (output lines unchanged)."""
    shown = {**result, "message": messages.render(result.get("message"), lang)}
    if "logs" in result:
        shown["logs"] = [messages.render(line, lang) for line in result["logs"]]
    return shown
