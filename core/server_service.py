"""Rules shared by the panel's routes and manage.py (design D13): what is allowed on a server now,
and how an install job is prepared. Synchronous; the routes call it through ``asyncio.to_thread``.
"""

from __future__ import annotations

import collections
import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import database
from core import backup_manager, disk, firewall, game_runs, jobs, messages, reconcile, runtime
from core.runtime import State
from core.steamcmd_job import InstallRequest

logger = logging.getLogger(__name__)
JOB_KINDS = ("install", "update", "repair")

# Automatic restart after a crash (spec server-lifecycle; change unattended-servers D2).
RESTART_DELAY_S = 10
CRASH_LIMIT = 3            # crashes within CRASH_WINDOW_S after which it is not started again
CRASH_WINDOW_S = 600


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


def ensure_room_for_steamcmd(install_path: str) -> None:
    """Refuse an install, update or repair on a drive with less than 2 GB free (spec disk-space);
    a drive that cannot be read is not refused here (SteamCMD reports its own error)."""
    try:
        free = disk.free_bytes(install_path)
    except OSError:
        return
    if free < disk.STEAMCMD_MIN_FREE:
        raise Refused(messages.message("steamcmd.no_space", path=str(install_path), free_bytes=free,
                                       needed_bytes=disk.STEAMCMD_MIN_FREE))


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
    ensure_room_for_steamcmd(inst["install_path"])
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


def start(inst: dict, driver: Any, cfg: dict) -> dict:
    """Start a server as the Start button does, firewall included; raises game_runs.StartRefused."""
    runtime_row(inst, driver)
    config = json.loads(inst["config_json"] or "{}")
    return game_runs.start(inst["id"], driver, inst["install_path"], config, cfg["paths"]["data"],
                           firewall_enabled=firewall.managed(cfg))


class CrashGuard:
    """The crash times of each server within the last CRASH_WINDOW_S, in memory: a panel restart
    starts the count again (design D2)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._times: dict[int, collections.deque[float]] = collections.defaultdict(collections.deque)
        self._lock = threading.Lock()

    def record(self, server_id: int) -> int:
        """Count one crash now; the number of crashes within the window, this one included."""
        with self._lock:
            now = self.clock()
            times = self._times[server_id]
            while times and now - times[0] > CRASH_WINDOW_S:
                times.popleft()
            times.append(now)
            return len(times)


_guard = CrashGuard()


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def auto_restart(server_id: int, cfg: dict, driver_for: Callable[[dict], Any], after_panel: bool = False) -> None:
    """Start a crashed server again if its automatic restart is on (spec server-lifecycle).

    After a crash it waits RESTART_DELAY_S first; ``after_panel`` is a game that ended while the
    panel was not running, started at once. The CRASH_LIMIT-th crash within CRASH_WINDOW_S leaves
    it crashed with a note. An operator who starts it meanwhile wins: nothing is started twice.
    It runs on its own thread and never raises: a server deleted meanwhile is simply left alone."""
    try:
        _auto_restart(server_id, cfg, driver_for, after_panel)
    except Exception:
        if database.get_instance_sync(server_id) is None:
            return                                  # deleted while it was being handled
        logger.exception("Automatic restart of server %s failed", server_id)


def _auto_restart(server_id: int, cfg: dict, driver_for: Callable[[dict], Any], after_panel: bool) -> None:
    inst = database.get_instance_sync(server_id)
    if not inst or not inst.get("auto_restart"):
        return
    row = runtime.get_runtime(server_id, initial=State.STOPPED)
    if row["state"] != State.CRASHED:
        return
    reason = row.get("last_reason") or messages.message("exit.ended_while_panel_down")
    crashes = _guard.record(server_id)
    if crashes >= CRASH_LIMIT:
        logger.warning("Server %s crashed %d times within %d s: not started again", server_id, crashes, CRASH_WINDOW_S)
        runtime.update_fields(server_id, restart_note=messages.message("restart.gave_up", count=crashes, reason=reason))
        return
    if not after_panel:
        time.sleep(RESTART_DELAY_S)
        if not database.get_instance_sync(server_id):
            return                                  # deleted meanwhile
        if runtime.get_runtime(server_id, initial=State.STOPPED)["state"] != State.CRASHED:
            return                                  # the operator acted meanwhile
    if jobs.active_job(server_id):
        return
    try:
        started = start(inst, driver_for(inst), cfg)
    except game_runs.StartRefused:
        return                                      # started by someone else meanwhile, or a job
    except Exception:
        logger.exception("Automatic restart of server %s failed", server_id)
        return
    if started["state"] != State.RUNNING:           # it could not even be launched: its reason shows
        return
    logger.info("Server %s started again automatically", server_id)
    note = (messages.message("restart.after_panel", at=_now_iso()) if after_panel
            else messages.message("restart.done", at=_now_iso(), reason=reason))
    runtime.update_fields(server_id, restart_note=note)


def restart_after_panel(server_ids: list[int], cfg: dict, driver_for: Callable[[dict], Any]) -> list[threading.Thread]:
    """Start again, each on its own thread, the servers whose game ended while the panel was not
    running (reconcile's ``ended``), when their automatic restart is on (design D3)."""
    threads = [threading.Thread(target=auto_restart, args=(server_id, cfg, driver_for),
                                kwargs={"after_panel": True}, name=f"restart-after-panel-{server_id}", daemon=True)
               for server_id in server_ids]
    for thread in threads:
        thread.start()
    return threads


# --- Backups (the Create backup button and the nightly maintenance) ---------------------------

def create_backup(inst: dict, driver: Any, cfg: dict, is_auto: bool = False) -> dict:
    """Back up the server's save files into a new ZIP and record it; ``is_auto`` marks the ones the
    maintenance makes (the only ones it prunes). Raises Refused while a job writes the files, or if
    the ZIP cannot be written."""
    ensure_no_active_job(inst["id"])
    paths = driver.get_backup_paths(inst["install_path"]) if driver else [inst["install_path"]]
    try:
        meta = backup_manager.create_backup_sync(inst["name"], paths, cfg["paths"]["backups"], inst["install_path"])
    except OSError as exc:
        raise Refused(messages.message("backup.create.failed", reason=str(exc)), status=500) from exc
    backup_id = database.create_backup_record_sync(inst["id"], meta["filename"], meta["path"], meta["size_bytes"],
                                                   is_auto=is_auto)
    return {**meta, "id": backup_id}


def prunable(backups: list[dict], keep: int) -> list[dict]:
    """The automatic backups beyond the newest ``keep`` (spec server-maintenance); never a manual,
    uploaded or imported one."""
    automatic = sorted((b for b in backups if b.get("is_auto")), key=lambda b: (b["created_at"] or "", b["id"]),
                       reverse=True)
    return list(reversed(automatic[keep:]))


def prune_auto_backups(server_id: int, keep: int | None) -> list[dict]:
    """Delete the server's automatic backups beyond ``keep`` (file and record), oldest first."""
    if not isinstance(keep, int) or keep < 1:
        return []
    removed = []
    for backup in prunable(database.list_backups_sync(server_id), keep):
        if backup_manager.delete_backup_file_sync(backup["path"]):
            database.delete_backup_record_sync(backup["id"])
            removed.append(backup)
    return removed
