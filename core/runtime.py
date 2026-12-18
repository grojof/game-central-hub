"""Stored state of each game server and its allowed transitions (design D10).

Transitions are atomic in the database: an ``UPDATE ... WHERE state IN (<allowed origins>)``
either changes the row or changes nothing, so two requests (or the panel and ``manage.py``) racing
to move the same server cannot both succeed.
"""

from __future__ import annotations

import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Callable

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert

from core import messages
from core.db_schema import server_runtime
from database import get_engine


class State(StrEnum):
    NOT_INSTALLED = "not_installed"
    INSTALLING = "installing"
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    CRASHED = "crashed"


TRANSITIONS: frozenset[tuple[State, State]] = frozenset({
    (State.NOT_INSTALLED, State.INSTALLING),
    (State.INSTALLING, State.STOPPED),
    (State.INSTALLING, State.NOT_INSTALLED),
    (State.STOPPED, State.STARTING),
    (State.STOPPED, State.INSTALLING),       # update or repair
    (State.STOPPED, State.NOT_INSTALLED),    # reconciliation: the game files are gone
    (State.CRASHED, State.STARTING),
    (State.CRASHED, State.INSTALLING),
    (State.STARTING, State.RUNNING),
    (State.STARTING, State.CRASHED),
    (State.STARTING, State.STOPPING),
    (State.RUNNING, State.STOPPING),
    (State.RUNNING, State.CRASHED),
    (State.STOPPING, State.STOPPED),
})

_FIELDS = frozenset(c.name for c in server_runtime.columns) - {"server_id", "state", "updated_at"}


class InvalidTransition(Exception):
    def __init__(self, server_id: int, current: State | None, target: State):
        self.server_id, self.current, self.target = server_id, current, target
        super().__init__(f"server {server_id}: cannot go from {current} to {target}")


def can_transition(origin: State, target: State) -> bool:
    return (origin, target) in TRANSITIONS


def initial_state(driver: Any, install_path: str, installed: Callable[[], bool]) -> State:
    """State for a server that has no stored state yet.

    Servers without a Steam app (the generic driver) have nothing to install. For Steam games the
    ``installed`` check (a complete manifest and executable) tells an existing installation apart
    from a new server.
    """
    if getattr(driver, "steam_app_id", None) is None:
        return State.STOPPED
    return State.STOPPED if installed() else State.NOT_INSTALLED


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _encode(fields: dict[str, Any]) -> dict[str, Any]:
    unknown = set(fields) - _FIELDS
    if unknown:
        raise TypeError(f"unknown runtime fields: {sorted(unknown)}")
    encoded = dict(fields)
    for key in ("last_reason", "notice", "restart_note"):     # stored catalog messages
        if key in encoded:
            encoded[key] = messages.dumps(encoded[key])
    if "last_lines" in encoded:
        lines = encoded["last_lines"]
        encoded["last_lines"] = None if lines is None else json.dumps(list(lines), ensure_ascii=False)
    if "run_env" in encoded:                                    # may hold secrets: never logged
        env = encoded["run_env"]
        encoded["run_env"] = json.dumps(env) if env else None
    if "stop_requested" in encoded:
        encoded["stop_requested"] = 1 if encoded["stop_requested"] else 0
    return encoded


def _decode(row) -> dict[str, Any]:
    data = dict(row)
    data["last_reason"] = messages.loads(data.get("last_reason"))
    data["notice"] = messages.loads(data.get("notice"))
    data["restart_note"] = messages.loads(data.get("restart_note"))
    data["last_lines"] = json.loads(data["last_lines"]) if data.get("last_lines") else []
    data["stop_requested"] = bool(data.get("stop_requested"))
    data["run_env"] = json.loads(data["run_env"]) if data.get("run_env") else None
    return data


def _select(conn, server_id: int):
    return conn.execute(select(server_runtime).where(server_runtime.c.server_id == server_id)).mappings().first()


def get_runtime(server_id: int, *, initial: State) -> dict[str, Any]:
    """The stored runtime row of a server, created as ``initial`` if it has none yet."""
    with get_engine().begin() as conn:
        conn.execute(insert(server_runtime).values(server_id=server_id, state=initial.value, updated_at=_now())
                     .on_conflict_do_nothing(index_elements=["server_id"]))
        return _decode(_select(conn, server_id))


def transition(server_id: int, target: State, **fields: Any) -> dict[str, Any]:
    """Move a server to ``target`` and store ``fields``; raises InvalidTransition if not allowed now."""
    origins = [origin.value for origin, to in TRANSITIONS if to is target]
    if target in (State.STOPPED, State.CRASHED, State.STARTING):
        fields.setdefault("run_env", None)    # a run's environment (secrets) lives only as long as the run
    values = {**_encode(fields), "state": target.value, "updated_at": _now()}
    with get_engine().begin() as conn:
        changed = conn.execute(update(server_runtime)
                               .where(server_runtime.c.server_id == server_id, server_runtime.c.state.in_(origins))
                               .values(**values)).rowcount
        if not changed:
            row = _select(conn, server_id)
            raise InvalidTransition(server_id, State(row["state"]) if row else None, target)
        return _decode(_select(conn, server_id))


def update_fields(server_id: int, **fields: Any) -> dict[str, Any]:
    """Store fields without changing the state (for example the pid once the launcher reports it)."""
    with get_engine().begin() as conn:
        conn.execute(update(server_runtime).where(server_runtime.c.server_id == server_id)
                     .values(**_encode(fields), updated_at=_now()))
        return _decode(_select(conn, server_id))
