import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

import database
from auth_utils import hash_password, init_auth, verify_session_token
from core.config import ConfigError, load_config, resolve_config_path
from core import game_runs, logsetup, reconcile
from core.driver_loader import get_driver, load_drivers
from routers import auth as auth_router
from routers import errors as errors_router
from routers import language as language_router
from routers import dashboard as dashboard_router
from routers import servers as servers_router
from routers import backups as backups_router
from routers import logs as logs_router
from routers import settings as settings_router
from routers import system as system_router

logsetup.configure(logging.INFO)

BASE_DIR = Path(__file__).parent
logger = logging.getLogger(__name__)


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
        await database.create_user(
            cfg["app"]["default_admin_username"],
            hash_password(cfg["app"]["default_admin_password"]),
        )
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
    try:
        yield
    finally:
        # The games keep running (decision 1): only stop watching them; the next start re-attaches.
        game_runs.forget()


app = FastAPI(title="Game Central Hub", lifespan=lifespan)


# ── Auth middleware ───────────────────────────────────────────────────────────

class AuthMiddleware(BaseHTTPMiddleware):
    _public = {"/login", "/logout", "/language"}
    _public_prefixes = ("/static", "/ws/")

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Always allow public routes
        if path in self._public or any(path.startswith(p) for p in self._public_prefixes):
            return await call_next(request)

        token = request.cookies.get("session")
        user_id = verify_session_token(token) if token else None

        if not user_id:
            return RedirectResponse(url="/login", status_code=302)

        user = await database.get_user_by_id(user_id)
        if not user:
            return RedirectResponse(url="/login", status_code=302)

        request.state.user = user
        return await call_next(request)


app.add_middleware(AuthMiddleware)
errors_router.install(app)

static_dir = BASE_DIR / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

app.include_router(auth_router.router)
app.include_router(language_router.router)
app.include_router(dashboard_router.router)
app.include_router(servers_router.router, prefix="/servers")
app.include_router(backups_router.router)
app.include_router(logs_router.router)
app.include_router(settings_router.router, prefix="/settings")
app.include_router(system_router.router, prefix="/system")
