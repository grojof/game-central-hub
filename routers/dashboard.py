import asyncio
from functools import partial
from pathlib import Path

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

import database
from auth_utils import get_current_user
from core.config import ConfigError, save_config
from core.process_manager import process_manager
from core.steamcmd_manager import detect_steamcmd, install_steamcmd

router = APIRouter()
BASE_DIR = Path(__file__).parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, user=Depends(get_current_user)):
    instances = await database.list_instances()
    servers = []
    for inst in instances:
        servers.append({**inst, "running": process_manager.is_running(inst["id"])})
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        context={"servers": servers, "user": user},
    )


@router.get("/api/stats/{instance_id}", response_class=HTMLResponse)
async def server_stats(instance_id: int, request: Request, user=Depends(get_current_user)):
    """Returns an HTML fragment with running status only (no CPU/RAM) for HTMX polling."""
    running = process_manager.is_running(instance_id)
    if running:
        html = (
            '<span class="flex items-center gap-1">'
            '<span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>'
            '<span class="text-emerald-400 text-xs font-medium">Online</span>'
            '</span>'
        )
    else:
        html = (
            '<span class="flex items-center gap-1">'
            '<span class="w-2 h-2 rounded-full bg-slate-600"></span>'
            '<span class="text-slate-500 text-xs font-medium">Offline</span>'
            '</span>'
        )
    return HTMLResponse(html)


@router.get("/api/steamcmd/status")
async def steamcmd_status(request: Request, user=Depends(get_current_user)):
    # include_version=False: only filesystem checks, no subprocess call → non-blocking
    loop = asyncio.get_running_loop()
    status = await loop.run_in_executor(
        None, detect_steamcmd, request.app.state.config, False
    )
    return JSONResponse(status)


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
            result = {**result, "ok": False, "message": "SteamCMD se instaló, pero no se pudo guardar su ruta.", "error": str(exc)}
            return JSONResponse(result, status_code=500)
    status_code = 200 if result.get("ok") else 400
    return JSONResponse(result, status_code=status_code)
