import asyncio
from functools import partial
from pathlib import Path

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

import database
from auth_utils import get_current_user
from core.config import ConfigError, save_config
from core import server_service
from core.driver_loader import get_driver
from core.steamcmd_manager import detect_steamcmd, install_steamcmd

router = APIRouter()
BASE_DIR = Path(__file__).parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, user=Depends(get_current_user)):
    instances = await database.list_instances()
    servers = []
    for inst in instances:
        row = await asyncio.to_thread(server_service.runtime_row, inst, get_driver(inst["driver_name"]))
        servers.append({**inst, "state": row["state"],
                        "running": row["state"] in ("starting", "running", "stopping")})
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        context={"servers": servers, "user": user},
    )


@router.get("/api/stats/{instance_id}", response_class=HTMLResponse)
async def server_stats(instance_id: int, request: Request, user=Depends(get_current_user)):
    """HTML fragment with the stored state of the server, for HTMX polling."""
    from routers.servers import _controls_fragment

    inst = await database.get_instance(instance_id)
    if not inst:
        return HTMLResponse("", status_code=404)
    row = await asyncio.to_thread(server_service.runtime_row, inst, get_driver(inst["driver_name"]))
    return HTMLResponse(_controls_fragment(row))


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
