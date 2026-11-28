from pathlib import Path

import psutil
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from auth_utils import get_current_user

router = APIRouter()
BASE_DIR = Path(__file__).parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("", response_class=HTMLResponse)
async def system_page(request: Request, user=Depends(get_current_user)):
    return templates.TemplateResponse(request, "system.html", context={"user": user})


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
