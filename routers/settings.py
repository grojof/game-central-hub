import copy
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from auth_utils import get_current_user
from core.config import ConfigError, save_config
from core.steamcmd_manager import detect_steamcmd

router = APIRouter()
BASE_DIR = Path(__file__).parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _cfg(request: Request) -> dict:
    return request.app.state.config


def _render(request: Request, cfg: dict, user, saved: bool = False, error: str | None = None):
    steamcmd = detect_steamcmd(cfg, include_version=False)
    return templates.TemplateResponse(
        request,
        "settings.html",
        context={"cfg": cfg, "steamcmd": steamcmd, "user": user, "saved": saved, "error": error},
    )


@router.get("", response_class=HTMLResponse)
async def settings_page(request: Request, user=Depends(get_current_user)):
    return _render(request, _cfg(request), user)


@router.post("", response_class=HTMLResponse)
async def settings_save(request: Request, user=Depends(get_current_user)):
    current = _cfg(request)
    # Work on a copy: the running configuration only changes once the file is safely written.
    cfg = copy.deepcopy(current)
    form = await request.form()

    # General
    try:
        cfg["app"]["session_expire_hours"] = int(form.get("session_expire_hours", 24))
    except ValueError:
        pass
    new_secret = form.get("secret_key", "").strip()
    if new_secret:
        cfg["app"]["secret_key"] = new_secret

    # Paths
    for key in ("servers_base", "backups", "data"):
        val = form.get(key, "").strip()
        if val:
            cfg["paths"][key] = val

    steamcmd_path = form.get("steamcmd_path", "").strip()
    if steamcmd_path:
        cfg["paths"]["steamcmd"] = steamcmd_path
    cfg["paths"]["steamcmd_auto_detect"] = "steamcmd_auto_detect" in form

    try:
        save_config(cfg, request.app.state.config_path)
    except ConfigError as exc:
        return _render(request, current, user, error=str(exc))

    current.clear()
    current.update(cfg)
    return _render(request, current, user, saved=True)
