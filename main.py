import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

import database
from auth_utils import hash_password, init_auth, safe_next, session_user
from core.config import ConfigError, load_config, resolve_config_path
from core import game_runs, logsetup, reconcile, scheduler, security_headers, server_service
from core.security_headers import SecurityHeadersMiddleware
from core.driver_loader import get_driver, load_drivers
from routers import auth as auth_router
from routers import errors as errors_router
from routers import language as language_router
from routers import dashboard as dashboard_router
from routers import servers as servers_router
from routers import backups as backups_router
from routers import live as live_router
from routers import settings as settings_router
from routers import system as system_router

logsetup.configure(logging.INFO)

BASE_DIR = Path(__file__).parent
logger = logging.getLogger(__name__)

# The automatic restart and the nightly maintenance run unless this is "0" (change
# unattended-servers): the test suite turns them off, since its games crash and stop on purpose.
UNATTENDED_ENV = "GAMEHUB_UNATTENDED"


def unattended_enabled() -> bool:
    return os.environ.get(UNATTENDED_ENV, "1").strip() != "0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    config_path = resolve_config_path()
    try:
        cfg = load_config(config_path)
    except ConfigError as exc:
        logger.error("%s", exc)
        raise
    logger.info("Using configuration file %s", config_path)
    app.state.config = cfg
    app.state.config_path = config_path

    init_auth(cfg["app"]["secret_key"], cfg["app"].get("session_expire_hours", 24))

    db_path = Path(cfg["paths"]["data"]) / "hub.db"
    try:
        await database.init_db(str(db_path))
    except database.DatabaseError as exc:
        logger.error("%s", exc)
        raise

    existing = await database.get_user_by_username(cfg["app"]["default_admin_username"])
    if not existing:
        user_id = await database.create_user(
            cfg["app"]["default_admin_username"],
            hash_password(cfg["app"]["default_admin_password"]),
        )
        # The default password only opens the page that replaces it (design D11).
        await database.set_must_change_password(user_id, True)
        logging.getLogger(__name__).info(
            "Created default admin user: %s", cfg["app"]["default_admin_username"]
        )

    load_drivers()

    # Before serving requests: re-attach to games that kept running, record the ones that ended,
    # mark jobs whose owner died as interrupted and delete old logs (design D11).
    report = await asyncio.to_thread(reconcile.reconcile, cfg["paths"]["data"],
                                     lambda inst: get_driver(inst["driver_name"]))
    logger.info("Reconciled: %d re-attached, %d ended while the panel was down, %d jobs interrupted, "
                "%d old logs removed", len(report.reattached), len(report.ended), len(report.interrupted),
                len(report.logs_removed))
    if unattended_enabled():
        # The games that were running when the panel or the machine stopped start again (design D3).
        server_service.restart_after_panel(report.ended, cfg, lambda inst: get_driver(inst["driver_name"]))
    # A game that crashes is started again if its automatic restart is on (change unattended-servers
    # D2), and each server's nightly maintenance runs at its time (D4).
    app.state.scheduler = None
    if unattended_enabled():
        driver_for = lambda inst: get_driver(inst["driver_name"])   # noqa: E731
        game_runs.on_crash = lambda server_id: server_service.auto_restart(server_id, app.state.config, driver_for)
        app.state.scheduler = asyncio.create_task(scheduler.run(lambda: app.state.config, driver_for))
    try:
        yield
    finally:
        game_runs.on_crash = None
        if app.state.scheduler is not None:
            app.state.scheduler.cancel()
            try:
                await app.state.scheduler
            except asyncio.CancelledError:
                pass
        # The games keep running (decision 1): only stop watching them; the next start re-attaches.
        game_runs.forget()


app = FastAPI(title="Game Central Hub", lifespan=lifespan)


# ── Auth middleware ───────────────────────────────────────────────────────────

class AuthMiddleware(BaseHTTPMiddleware):
    _public = {"/login", "/logout", "/language"}
    _public_prefixes = ("/static",)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Always allow public routes
        if path in self._public or any(path.startswith(p) for p in self._public_prefixes):
            return await call_next(request)

        user = await session_user(request.cookies.get("session"))
        if not user:
            return _to_login(request)

        request.state.user = user
        if user["must_change_password"] and path != PASSWORD_PAGE:
            return _to_password_change(request)
        return await call_next(request)


PASSWORD_PAGE = "/account/password"


def _is_stream(path: str) -> bool:
    return path == "/events" or path.endswith("/events") or path.endswith("/console/stream")


def _to_password_change(request: Request) -> Response:
    """While the default password is in use, everything leads to the page that replaces it."""
    if request.headers.get("hx-request") == "true":
        return Response(status_code=403, headers={"HX-Redirect": PASSWORD_PAGE})
    return RedirectResponse(url=PASSWORD_PAGE, status_code=303)


def _to_login(request: Request) -> Response:
    """Without a valid session: the whole page goes to the login page, which then returns to
    where the operator was (design D8). A background request (htmx or the page's act()) gets 401
    with HX-Redirect, never the login page itself, which would end up inside part of the page.
    A live stream gets a bare 401: EventSource cannot follow a redirect; the page then asks a
    normal route, which takes it to the login page (design D3)."""
    if _is_stream(request.url.path):
        return Response(status_code=401)
    if request.headers.get("hx-request") == "true":
        current = urlsplit(request.headers.get("hx-current-url", ""))
        same_site = not current.netloc or current.netloc == request.url.netloc
        page = current.path + (f"?{current.query}" if current.query else "") if current.path and same_site else ""
        target = safe_next(page)
        location = "/login" + (f"?{urlencode({'next': target})}" if target != "/" else "")
        return Response(status_code=401, headers={"HX-Redirect": location})
    here = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    target = safe_next(here)
    return RedirectResponse(url="/login" + (f"?{urlencode({'next': target})}" if target != "/" else ""),
                            status_code=302)


app.add_middleware(AuthMiddleware)
# Starlette runs the last added middleware first. The security headers wrap every answer of the app
# (the error page adds them itself), and the proxy headers go outermost, so everything after them
# sees the real client and scheme behind a proxy on this machine (change secure-remote-access D1).
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=security_headers.TRUSTED_PROXY)
errors_router.install(app)

static_dir = BASE_DIR / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

app.include_router(auth_router.router)
app.include_router(language_router.router)
app.include_router(dashboard_router.router)
app.include_router(servers_router.router, prefix="/servers")
app.include_router(backups_router.router)
app.include_router(live_router.router)
app.include_router(settings_router.router, prefix="/settings")
app.include_router(system_router.router, prefix="/system")
