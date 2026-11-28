"""Rules shared by the panel's routes and manage.py (design D13): what is allowed on a server now,
and how an install job is prepared. Synchronous; the routes call it through ``asyncio.to_thread``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core import jobs, messages, reconcile, runtime
from core.runtime import State
from core.steamcmd_job import InstallRequest

JOB_KINDS = ("install", "update", "repair")


class Refused(Exception):
    """The action is refused or failed; ``message`` says why, ``status`` is the HTTP status to use
    (404 not found, 409 conflicting state, 422 invalid input, 429 too many attempts, 500 failure)
    and ``details`` are extra lines (messages or plain text) shown under it."""

    def __init__(self, message: messages.Message, status: int = 409, details: list | None = None):
        self.message, self.status, self.details = message, status, list(details or [])
        super().__init__(messages.render(message))


def runtime_row(inst: dict, driver: Any) -> dict:
    """The server's stored state, created from what is on disk the first time it is asked for."""
    return runtime.get_runtime(inst["id"], initial=reconcile.installed_state(driver, inst["install_path"]))


def ensure_no_active_job(server_id: int) -> None:
    """Refuse an action while an install, update or repair is queued or running for the server."""
    active = jobs.active_job(server_id)
    if active:
        raise Refused(messages.message(f"job.busy.{active['kind']}", job=active["id"]))


def default_kind(row: dict) -> str:
    return "install" if row["state"] == State.NOT_INSTALLED else "update"


def prepare_install(inst: dict, driver: Any, kind: str | None, steamcmd: list[str], steamcmd_dir: Path,
                    data_dir: str | Path, owner_kind: str = "panel") -> tuple[dict, InstallRequest]:
    """Create the job (the lock) and the request to run it; raises Refused when it cannot run now."""
    if getattr(driver, "steam_app_id", None) is None:
        raise Refused(messages.message("server.install.not_supported"), status=400)
    row = runtime_row(inst, driver)
    kind = kind or default_kind(row)
    if kind not in JOB_KINDS:
        raise Refused(messages.message("server.install.bad_kind"), status=400)
    if row["state"] in (State.STARTING, State.RUNNING, State.STOPPING):
        raise Refused(messages.message("server.install.stop_first"))
    try:
        job = jobs.create_job(inst["id"], kind, owner_kind=owner_kind)
    except jobs.JobBusyError as exc:
        raise Refused(exc.message) from None
    install_dir = Path(inst["install_path"])
    install_dir.mkdir(parents=True, exist_ok=True)
    driver.pre_update(str(install_dir))   # e.g. stale RocksDB locks before SteamCMD writes files
    request = InstallRequest(server_id=inst["id"], kind=kind, app_id=int(driver.steam_app_id),
                             install_dir=install_dir, server_executable=getattr(driver, "server_executable", None),
                             steamcmd=steamcmd, steamcmd_dir=Path(steamcmd_dir), data_dir=Path(data_dir))
    return job, request
