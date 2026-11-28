"""Install, update and repair jobs and the one-active-job-per-server lock (design D3, D4).

The database is the lock: the partial unique index ``jobs_one_active`` lets only one queued or
running job exist per server, for every process that uses the database (the panel and
``manage.py``). Creating a second one raises :class:`JobBusyError` with the active job.

All functions are synchronous: job work runs in threads, and the panel calls them through
``asyncio.to_thread``.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from typing import Any

import psutil
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from core import messages
from core.db_schema import ACTIVE_JOB_STATUSES, JOB_KINDS, JOB_STATUSES, jobs
from database import get_engine

FINAL_STATUSES = frozenset(JOB_STATUSES) - set(ACTIVE_JOB_STATUSES)
PROGRESS_INTERVAL_S = 2.0

_last_progress_write: dict[int, float] = {}
_cancel_events: dict[int, threading.Event] = {}
_registry_lock = threading.Lock()


class JobBusyError(Exception):
    """Another job is queued or running for the same server."""

    def __init__(self, job: dict[str, Any]):
        self.job = job
        self.message = messages.message(f"job.busy.{job['kind']}", job=job["id"])
        super().__init__(messages.render(self.message))


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _decode(row) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    data["result"] = messages.loads(data.get("result"))
    return data


def _owner() -> tuple[int, float]:
    me = psutil.Process()
    return me.pid, me.create_time()


def get_job(job_id: int) -> dict[str, Any] | None:
    with get_engine().connect() as conn:
        return _decode(conn.execute(select(jobs).where(jobs.c.id == job_id)).mappings().first())


def active_job(server_id: int) -> dict[str, Any] | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(jobs).where(jobs.c.server_id == server_id,
                                              jobs.c.status.in_(ACTIVE_JOB_STATUSES))).mappings().first()
        return _decode(row)


def active_jobs() -> list[dict[str, Any]]:
    """Every queued or running job, of every server."""
    with get_engine().connect() as conn:
        rows = conn.execute(select(jobs).where(jobs.c.status.in_(ACTIVE_JOB_STATUSES))).mappings()
        return [_decode(row) for row in rows]


def last_job(server_id: int) -> dict[str, Any] | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(jobs).where(jobs.c.server_id == server_id)
                           .order_by(jobs.c.id.desc()).limit(1)).mappings().first()
        return _decode(row)


def list_jobs(server_id: int, limit: int = 20) -> list[dict[str, Any]]:
    with get_engine().connect() as conn:
        rows = conn.execute(select(jobs).where(jobs.c.server_id == server_id)
                            .order_by(jobs.c.id.desc()).limit(limit)).mappings()
        return [_decode(row) for row in rows]


def create_job(server_id: int, kind: str, owner_kind: str = "panel", log_path: str | None = None) -> dict[str, Any]:
    """Create a queued job; raises JobBusyError if the server already has an active one."""
    if kind not in JOB_KINDS:
        raise ValueError(f"unknown job kind {kind!r}")
    pid, created = _owner()
    try:
        with get_engine().begin() as conn:
            job_id = conn.execute(insert(jobs).values(
                server_id=server_id, kind=kind, status="queued", created_at=_now(), log_path=log_path,
                owner_pid=pid, owner_create_time=created, owner_kind=owner_kind)).inserted_primary_key[0]
    except IntegrityError as exc:
        if "jobs.server_id" not in str(exc.orig) and "UNIQUE" not in str(exc.orig):
            raise
        active = active_job(server_id)
        if active is None:  # finished between the insert and this read: let the caller retry
            raise
        raise JobBusyError(active) from None
    return get_job(job_id)


def start_job(job_id: int) -> dict[str, Any]:
    with get_engine().begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == job_id, jobs.c.status.in_(ACTIVE_JOB_STATUSES))
                     .values(status="running", started_at=_now(), attempt=jobs.c.attempt + 1))
    return get_job(job_id)


def set_log_path(job_id: int, log_path: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == job_id).values(log_path=log_path))


def set_attempt(job_id: int, attempt: int) -> None:
    with get_engine().begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == job_id).values(attempt=attempt))


def update_progress(job_id: int, progress: float | None = None, phase: str | None = None, force: bool = False) -> None:
    """Store progress, at most every PROGRESS_INTERVAL_S seconds unless ``force``."""
    now = time.monotonic()
    if not force and now - _last_progress_write.get(job_id, -PROGRESS_INTERVAL_S) < PROGRESS_INTERVAL_S:
        return
    _last_progress_write[job_id] = now
    values: dict[str, Any] = {}
    if progress is not None:
        values["progress"] = float(progress)
    if phase is not None:
        values["phase"] = phase
    if values:
        with get_engine().begin() as conn:
            conn.execute(update(jobs).where(jobs.c.id == job_id).values(**values))


def finish_job(job_id: int, status: str, result: messages.Message | None) -> dict[str, Any]:
    if status not in FINAL_STATUSES:
        raise ValueError(f"{status!r} is not a final job status")
    with get_engine().begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == job_id)
                     .values(status=status, ended_at=_now(), result=messages.dumps(result)))
    _last_progress_write.pop(job_id, None)
    return get_job(job_id)


def owner_alive(job: dict[str, Any]) -> bool:
    """Whether the process that created the job is still running (pid and creation time match)."""
    pid, created = job.get("owner_pid"), job.get("owner_create_time")
    if not pid or created is None:
        return False
    try:
        return abs(psutil.Process(pid).create_time() - created) < 0.01
    except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError):
        return False


def is_own_job(job: dict[str, Any]) -> bool:
    pid, created = _owner()
    return job.get("owner_pid") == pid and abs((job.get("owner_create_time") or 0) - created) < 0.01


# --- Cancellation (jobs running in this process) --------------------------------------------------

def register_cancel(job_id: int) -> threading.Event:
    with _registry_lock:
        event = _cancel_events[job_id] = threading.Event()
    return event


def unregister_cancel(job_id: int) -> None:
    with _registry_lock:
        _cancel_events.pop(job_id, None)


def request_cancel(job_id: int) -> bool:
    """Signal a job running in this process to stop; False if it is not running here."""
    with _registry_lock:
        event = _cancel_events.get(job_id)
    if event is None:
        return False
    event.set()
    return True
