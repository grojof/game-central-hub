"""The nightly maintenance of a server: stop it cleanly, back it up, start it again (spec
server-maintenance; change unattended-servers D5).

``run_due`` is what the scheduler calls every tick; ``run`` is one maintenance. Both are
synchronous (the scheduler runs them in a thread) and never raise: what happened is stored as the
server's last result, a catalog message shown on its page.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Callable

import database
from core import game_runs, jobs, messages, runtime, scheduler, server_service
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
    was_running = runtime.get_runtime(server_id, initial=State.STOPPED)["state"] in ACTIVE
    if was_running:
        grace = getattr(driver, "stop_grace_s", None) or game_runs.DEFAULT_GRACE_S
        logger.info("Maintenance of server %s: stopping the game", server_id)
        if not _stop_and_wait(server_id, grace):
            result = messages.message("maintenance.not_stopped", at=_now_iso())
            _record(server_id, result)
            return result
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
