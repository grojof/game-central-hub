import asyncio
import copy
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
import psutil

from core import connection, firewall, i18n, messages
from core.server_service import Refused
from core.web import request_language, templates

from auth_utils import get_current_user
from core.config import ConfigError, save_config
from core.steamcmd_manager import detect_steamcmd

router = APIRouter()


def _cfg(request: Request) -> dict:
    return request.app.state.config


def nearest_existing(path: str) -> Path:
    """The folder itself, or its nearest parent that exists (a folder not created yet will be on
    that parent's drive)."""
    folder = Path(path).absolute()
    while not folder.exists() and folder.parent != folder:
        folder = folder.parent
    return folder


def _disks(cfg: dict) -> list[dict]:
    """Free and total space of the drives holding the games and the panel's data (design D9)."""
    found = []
    for key, label in (("servers_base", "settings.system.games_drive"), ("data", "settings.system.data_drive")):
        folder = nearest_existing(cfg["paths"][key])
        try:
            usage = psutil.disk_usage(str(folder))
        except OSError:
            usage = None
        found.append({"label": label, "drive": folder.anchor or str(folder), "usage": usage})
    return found


def _render(request: Request, cfg: dict, user, saved: bool = False, error: str | None = None,
            data_moved: bool = False, status_code: int = 200):
    steamcmd = detect_steamcmd(cfg, include_version=False)
    return templates.TemplateResponse(
        request,
        "settings.html",
        context={"cfg": cfg, "steamcmd": steamcmd, "user": user, "saved": saved, "error": error,
                 "public_address": cfg["app"].get("public_address"), "disks": _disks(cfg),
                 "manage_firewall": firewall.managed(cfg),
                 "data_moved": data_moved},
        status_code=status_code,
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

    # The database stays where it is: a different data folder starts the panel with an empty one
    # unless the operator moves it, so the change needs their confirmation (spec panel-ui).
    data_moved = cfg["paths"]["data"] != current["paths"]["data"]
    if data_moved and "confirm_data_move" not in form:
        return _render(request, current, user, status_code=422,
                       error=i18n.t(request_language(request), "settings.data_confirm.required"))

    steamcmd_path = form.get("steamcmd_path", "").strip()
    if steamcmd_path:
        cfg["paths"]["steamcmd"] = steamcmd_path
    cfg["paths"]["steamcmd_auto_detect"] = "steamcmd_auto_detect" in form

    try:
        save_config(cfg, request.app.state.config_path)
    except ConfigError as exc:
        return _render(request, current, user,
                       error=messages.render(exc.message, request_language(request)) if exc.message else str(exc))

    current.clear()
    current.update(cfg)
    return _render(request, current, user, saved=True, data_moved=data_moved)


# ── Network: the public address (spec server-connection, design D7) ───────────────────────────

def _store_network_setting(request: Request, key: str, value, saved: str):
    """Save one ``app`` setting of the Network card (None removes it) and answer the card; the
    running configuration changes only once the file is written."""
    current = _cfg(request)
    cfg = copy.deepcopy(current)
    if value is None:
        cfg["app"].pop(key, None)
    else:
        cfg["app"][key] = value
    try:
        save_config(cfg, request.app.state.config_path)
    except ConfigError as exc:
        raise Refused(exc.message or messages.message("settings.save_failed", path=str(request.app.state.config_path),
                                                      reason=str(exc)), status=500) from exc
    current.clear()
    current.update(cfg)
    return templates.TemplateResponse(request, "partials/network_settings.html",
                                      context={"public_address": cfg["app"].get("public_address"),
                                               "manage_firewall": firewall.managed(cfg), "network_saved": saved})


def _store_public_address(request: Request, value: str | None):
    return _store_network_setting(request, "public_address", value, "address")


@router.post("/firewall", response_class=HTMLResponse)
async def firewall_save(request: Request, user=Depends(get_current_user)):
    """Whether the panel opens each game's ports in Windows Firewall (spec game-firewall)."""
    form = await request.form()
    return _store_network_setting(request, "manage_firewall", "manage_firewall" in form, "firewall")


@router.post("/public-address", response_class=HTMLResponse)
async def public_address_save(request: Request, user=Depends(get_current_user)):
    form = await request.form()
    try:
        value = connection.public_address(str(form.get("public_address", "")))
    except ValueError:
        raise Refused(messages.message("settings.network.invalid"), status=422) from None
    return _store_public_address(request, value)


@router.post("/public-address/detect", response_class=HTMLResponse)
async def public_address_detect(request: Request, user=Depends(get_current_user)):
    """The only request the panel makes to the internet, and only from this button."""
    try:
        value = await asyncio.to_thread(connection.detect_public_address)
    except connection.DetectError as exc:
        raise Refused(messages.message("settings.network.detect_failed", reason=str(exc)), status=502) from exc
    return _store_public_address(request, value)
