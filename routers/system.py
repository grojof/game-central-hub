
import logging

import psutil
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from core import prerequisites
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


@router.get("", response_class=HTMLResponse)
async def system_page(request: Request, user=Depends(get_current_user)):
    prereqs = _game_prerequisites(request_language(request))
    return templates.TemplateResponse(request, "system.html", context={"user": user, "prereqs": prereqs})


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
