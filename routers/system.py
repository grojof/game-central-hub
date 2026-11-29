
import asyncio
import copy
import logging

import psutil
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from core import disk, messages, prerequisites, updates, version
from core.config import ConfigError, save_config
from core.server_service import Refused
from core.web import request_language, templates

from auth_utils import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


def _game_prerequisites(lang: str) -> list[prerequisites.Shown]:
    """What games need from Windows, checked now (spec panel-ui "The System page shows the game
    prerequisites"). An installation without the manifest still shows the rest of the page."""
    try:
        return [prerequisites.describe(result, lang) for result in prerequisites.check_all()]
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("Game prerequisites not shown: %s", exc)
        return []


def _updates_view(request: Request, saved: bool = False) -> dict:
    """What the Updates card shows (change panel-updates D4)."""
    cfg = request.app.state.config
    record = updates.stored(cfg) or {}
    error = record.get("error")
    return {"installed": version.installed(), "checked_at": record.get("checked_at"),
            "error": messages.render(error, request_language(request)) if error else None,
            "newer": updates.available(cfg), "daily": updates.check_enabled(cfg), "saved": saved,
            "last": _last_update(request)}


def _last_update(request: Request) -> dict | None:
    shown = updates.result_message(request.app.state.config)
    if not shown:
        return None
    state, message = shown
    return {"status": state, "text": messages.render(message, request_language(request))}


def _updates_card(request: Request, saved: bool = False) -> HTMLResponse:
    return templates.TemplateResponse(request, "partials/updates.html",
                                      context={"updates": _updates_view(request, saved)})


@router.get("", response_class=HTMLResponse)
async def system_page(request: Request, user=Depends(get_current_user)):
    prereqs = _game_prerequisites(request_language(request))
    return templates.TemplateResponse(request, "system.html", context={
        "user": user, "prereqs": prereqs, "updates": _updates_view(request),
        "low_disks": await asyncio.to_thread(disk.low, request.app.state.config)})


@router.post("/updates/check", response_class=HTMLResponse)
async def updates_check(request: Request, user=Depends(get_current_user)):
    """Check now (spec panel-updates "The panel checks for a newer version")."""
    await asyncio.to_thread(updates.check, request.app.state.config)
    return _updates_card(request)


@router.post("/update", response_class=HTMLResponse)
async def update_start(request: Request, user=Depends(get_current_user)):
    """Update pressed and confirmed (spec panel-updates "Updating is refused when it is not safe"):
    a refusal is the usual alert; otherwise the page waits for the panel to come back (D7)."""
    result = await asyncio.to_thread(updates.start_update, request.app.state.config)
    return templates.TemplateResponse(request, "partials/update_progress.html", context={"result": result})


@router.get("/update/status")
async def update_status(request: Request, user=Depends(get_current_user)):
    """What the waiting page polls while the panel restarts (design D7)."""
    state, to = await asyncio.to_thread(updates.status, request.app.state.config)
    return JSONResponse({"status": state, "to": to})


@router.post("/updates/settings", response_class=HTMLResponse)
async def updates_settings(request: Request, user=Depends(get_current_user)):
    """Whether the panel checks for updates once a day (``app.check_updates``)."""
    form = await request.form()
    current = request.app.state.config
    cfg = copy.deepcopy(current)
    cfg["app"]["check_updates"] = "check_updates" in form
    try:
        save_config(cfg, request.app.state.config_path)
    except ConfigError as exc:
        raise Refused(exc.message or messages.message("settings.save_failed", path=str(request.app.state.config_path),
                                                      reason=str(exc)), status=500) from exc
    current.clear()
    current.update(cfg)
    return _updates_card(request, saved=True)


@router.get("/api/metrics")
async def system_metrics(user=Depends(get_current_user)):
    cpu = psutil.cpu_percent(interval=None)
    vm = psutil.virtual_memory()
    return JSONResponse({
        "cpu_percent": cpu,
        "ram_used_mb": round(vm.used / 1024 / 1024),
        "ram_total_mb": round(vm.total / 1024 / 1024),
        "ram_percent": vm.percent,
    })
