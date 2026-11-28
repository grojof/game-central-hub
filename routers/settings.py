from pathlib import Path

import yaml
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from auth_utils import get_current_user
from core.steamcmd_manager import detect_steamcmd

router = APIRouter()
BASE_DIR = Path(__file__).parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _cfg(request: Request) -> dict:
    return request.app.state.config


def _save_config(config: dict):
    path = BASE_DIR / "config.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)


@router.get("", response_class=HTMLResponse)
async def settings_page(request: Request, user=Depends(get_current_user)):
    cfg = _cfg(request)
    steamcmd = detect_steamcmd(cfg, include_version=False)
    return templates.TemplateResponse(
        request,
        "settings.html",
        context={"cfg": cfg, "steamcmd": steamcmd, "user": user, "saved": False},
    )


@router.post("", response_class=HTMLResponse)
async def settings_save(request: Request, user=Depends(get_current_user)):
    cfg = _cfg(request)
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

    _save_config(cfg)

    steamcmd = detect_steamcmd(cfg, include_version=False)
    return templates.TemplateResponse(
        request,
        "settings.html",
        context={"cfg": cfg, "steamcmd": steamcmd, "user": user, "saved": True},
    )
