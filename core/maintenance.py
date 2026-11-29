"""The nightly maintenance of a server: stop it cleanly, back it up, start it again (spec
server-maintenance; change unattended-servers D5).

``run_due`` is what the scheduler calls every tick; ``run`` is one maintenance. Both are
synchronous (the scheduler runs them in a thread) and never raise: what happened is stored as the
server's last result, a catalog message shown on its page.
"""

from __future__ import annotations

import dataclasses
import logging
import time
from datetime import datetime
from typing import Any, Callable

import database
from core import game_runs, game_updates, jobs, messages, runtime, scheduler, server_service, steamcmd_job
from core.runtime import State

logger = logging.getLogger(__name__)
STOP_MARGIN_S = 30       # on top of the game's grace period, for the forced end and its children
ACTIVE = (State.STARTING, State.RUNNING, State.STOPPING)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _record(server_id: int, result: messages.Message) -> None:
    database.update_instance_settings_sync(server_id, last_maintenance_result=messages.dumps(result))


def _stop_and_wait(server_id: int, grace: float) -> bool:
    game_runs.stop(server_id, grace)
    deadline = time.monotonic() + grace + STOP_MARGIN_S
    while time.monotonic() < deadline:
        if runtime.get_runtime(server_id, initial=State.STOPPED)["state"] not in ACTIVE:
            return True
        time.sleep(0.25)
    return False


# Overrides for the update job's request (tests make its retries and samples short).
UPDATE_REQUEST: dict[str, Any] = {}


def _fresh_game_check(inst: dict, cfg: dict, driver: Any) -> bool:
    """Check Steam for this server now (change game-updates-and-disk D4) and say whether the
    maintenance should install an update. A failed check only means no update tonight."""
    if not inst.get("auto_update_game") or game_updates.installed_build(inst, driver) is None or jobs.active_jobs():
        return False
    try:
        game_updates.check(inst, cfg, driver)
    except Exception:
        logger.exception("Maintenance of server %s: the game update check failed", inst["id"])
        return False
    found = game_updates.view(database.get_instance_sync(inst["id"]) or inst, driver)
    return bool(found and found["pending"])


def _update_game(inst: dict, cfg: dict, driver: Any, backup_file: str) -> messages.Message | None:
    """Install the pending update as an update job, in this thread; the result to record."""
    server_id = inst["id"]
    old = game_updates.installed_build(inst, driver)
    steam = game_updates.STEAMCMD(cfg)
    if steam is None:
        return messages.message("maintenance.update_failed", at=_now_iso(), file=backup_file,
                                reason=messages.message("steamcmd.not_detected"))
    try:
        job, request = server_service.prepare_install(inst, driver, "update", steam[0], steam[1], cfg["paths"]["data"])
    except server_service.Refused as exc:
        logger.warning("Maintenance of server %s: the update was not started: %s", server_id, exc)
        return messages.message("maintenance.update_failed", at=_now_iso(), file=backup_file, reason=exc.message)
    if UPDATE_REQUEST:
        request = dataclasses.replace(request, **UPDATE_REQUEST)
    logger.info("Maintenance of server %s: installing the game update (job %s)", server_id, job["id"])
    finished = steamcmd_job.run_install_job(job["id"], request)
    if finished["status"] != "succeeded":
        reason = finished.get("result") or messages.message("job.failed.no_result", count=1, last_lines="")
        return messages.message("maintenance.update_failed", at=_now_iso(), file=backup_file, reason=reason)
    new = game_updates.installed_build(inst, driver)
    logger.info("Maintenance of server %s: the game was updated from build %s to %s", server_id, old, new)
    return messages.message("maintenance.done_updated", at=_now_iso(), file=backup_file, old=old, new=new)


def run(server_id: int, cfg: dict, driver_for: Callable[[dict], Any]) -> messages.Message | None:
    """One maintenance of ``server_id``; returns the result it recorded (None: the server is gone)."""
    inst = database.get_instance_sync(server_id)
    if not inst:
        return None
    driver = driver_for(inst)
    active = jobs.active_job(server_id)
    if active:
        result = messages.message("maintenance.skipped_job", at=_now_iso(), job=active["id"])
        logger.info("Maintenance of server %s skipped: job %s is in progress", server_id, active["id"])
        _record(server_id, result)
        return result
    update_wanted = _fresh_game_check(inst, cfg, driver)
    was_running = runtime.get_runtime(server_id, initial=State.STOPPED)["state"] in ACTIVE
    if was_running:
        grace = getattr(driver, "stop_grace_s", None) or game_runs.DEFAULT_GRACE_S
        logger.info("Maintenance of server %s: stopping the game", server_id)
        if not _stop_and_wait(server_id, grace):
            result = messages.message("maintenance.not_stopped", at=_now_iso())
            _record(server_id, result)
            return result
    backup = None
    try:
        backup = server_service.create_backup(inst, driver, cfg, is_auto=True)
        server_service.prune_auto_backups(server_id, inst.get("keep_auto_backups"))
        key = "maintenance.done_restarted" if was_running else "maintenance.done"
        result = messages.message(key, at=_now_iso(), file=backup["filename"])
        logger.info("Maintenance of server %s: backed up to %s", server_id, backup["filename"])
    except server_service.Refused as exc:
        result = messages.message("maintenance.backup_failed", at=_now_iso(), reason=exc.message)
        logger.warning("Maintenance of server %s: %s", server_id, messages.render(exc.message))
    except Exception as exc:
        result = messages.message("maintenance.backup_failed", at=_now_iso(),
                                  reason=messages.message("backup.create.failed", reason=str(exc)))
        logger.exception("Maintenance of server %s: the backup failed", server_id)
    if backup is not None and update_wanted:        # never an update without this maintenance's backup
        result = _update_game(inst, cfg, driver, backup["filename"]) or result
    if was_running:
        try:
            server_service.start(inst, driver, cfg)
            logger.info("Maintenance of server %s: the game was started again", server_id)
        except game_runs.StartRefused as exc:
            logger.warning("Maintenance of server %s: the game was not started again: %s", server_id, exc)
        except Exception:
            logger.exception("Maintenance of server %s: the game could not be started again", server_id)
    _record(server_id, result)
    return result


def run_due(now: datetime, cfg: dict, driver_for: Callable[[dict], Any]) -> list[int]:
    """Run, one after another, the maintenances due at ``now`` (local wall clock); the ids run.

    The slot is recorded before each run, so a second tick or a crash during the run never runs
    it twice (spec "Two ticks in the same minute")."""
    ran = []
    for inst in database.list_instances_sync():
        slot = scheduler.due(inst, now)
        if slot is None:
            continue
        database.update_instance_settings_sync(inst["id"], last_maintenance_at=slot.isoformat())
        try:
            run(inst["id"], cfg, driver_for)
        except Exception:
            logger.exception("Maintenance of server %s failed", inst["id"])
        ran.append(inst["id"])
    return ran
