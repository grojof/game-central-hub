"""What the panel checks when it starts, before serving requests (design D11).

1. Jobs left queued or running by a process that no longer exists become ``interrupted``; the
   SteamCMD processes still working on that server's folder are stopped and the server's state is
   recomputed from what is on disk. A job whose owner is still alive (a running ``manage.py``) is
   left alone.
2. Servers recorded as starting, running or stopping are re-attached if their game is still the
   same process (pid, creation time, executable), or recorded as having ended while the panel was
   not running.
3. Job and run logs older than the retention limit are deleted.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import psutil

import database
from core import game_runs, jobs, logfiles, messages, runtime
from core.processes import kill_tree
from core.runtime import InvalidTransition, State

logger = logging.getLogger(__name__)


@dataclass
class Report:
    reattached: list[int] = field(default_factory=list)
    ended: list[int] = field(default_factory=list)
    interrupted: list[int] = field(default_factory=list)
    stray_steamcmd: list[int] = field(default_factory=list)
    logs_removed: list[Path] = field(default_factory=list)


def installed_state(driver: Any, install_path: str) -> State:
    """Stopped if the game is complete on disk (or there is nothing to install), else not installed."""
    from core.steamcmd_job import is_installed

    app_id = getattr(driver, "steam_app_id", None)
    if driver is None or app_id is None:
        return State.STOPPED
    return State.STOPPED if is_installed(install_path, app_id, getattr(driver, "server_executable", None)) \
        else State.NOT_INSTALLED


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _stray_steamcmd(install_path: str) -> list[int]:
    """SteamCMD sessions (real or fake) whose +force_install_dir is this server's folder."""
    found = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        cmdline = proc.info.get("cmdline") or []
        if "+force_install_dir" in cmdline:
            index = cmdline.index("+force_install_dir")
            if index + 1 < len(cmdline) and _same_path(cmdline[index + 1], install_path):
                found.append(proc.info["pid"])
    return found


def _settle(server_id: int, target: State, **fields) -> None:
    try:
        runtime.transition(server_id, target, **fields)
    except InvalidTransition as exc:
        logger.warning("Reconciliation could not move server %s: %s", server_id, exc)


def reconcile(data_dir: str | Path, driver_for: Callable[[dict], Any]) -> Report:
    report = Report()
    instances = {inst["id"]: inst for inst in database.list_instances_sync()}

    for job in jobs.active_jobs():
        if jobs.owner_alive(job):
            continue
        jobs.finish_job(job["id"], "interrupted", messages.message("job.interrupted"))
        report.interrupted.append(job["id"])
        inst = instances.get(job["server_id"])
        if inst is None:
            continue
        for pid in _stray_steamcmd(inst["install_path"]):
            kill_tree(pid)
            report.stray_steamcmd.append(pid)
        row = runtime.get_runtime(inst["id"], initial=State.STOPPED)
        if row["state"] == State.INSTALLING:
            _settle(inst["id"], installed_state(driver_for(inst), inst["install_path"]))

    for server_id, inst in instances.items():
        row = runtime.get_runtime(server_id, initial=installed_state(driver_for(inst), inst["install_path"]))
        if row["state"] not in (State.STARTING, State.RUNNING, State.STOPPING):
            continue
        if game_runs.reattach(server_id, row, driver_for(inst), inst["install_path"]):
            report.reattached.append(server_id)
            continue
        if row["state"] == State.STOPPING:
            _settle(server_id, State.STOPPED, pid=None)
        else:
            _settle(server_id, State.CRASHED, pid=None, last_exit_code=None,
                    last_reason=messages.message("exit.ended_while_panel_down"))
            report.ended.append(server_id)

    report.logs_removed = logfiles.cleanup(data_dir)
    logfiles.remove_launch_requests(data_dir)
    return report
