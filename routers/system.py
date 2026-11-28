
import psutil
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from core.web import templates

from auth_utils import get_current_user

router = APIRouter()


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
