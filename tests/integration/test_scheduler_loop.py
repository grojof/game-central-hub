"""The panel's schedule loop runs a due maintenance once (change unattended-servers D4, task 4.4)."""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest

import database
from core import maintenance, scheduler

pytestmark = pytest.mark.integration


def test_a_due_maintenance_runs_once_over_many_ticks(db, tmp_path, monkeypatch):
    sid = database.create_instance_sync("S", "generic", str(tmp_path / "s"))
    other = database.create_instance_sync("Off", "generic", str(tmp_path / "o"))
    database.update_instance_settings_sync(other, maintenance_enabled=0)
    ran: list[int] = []
    monkeypatch.setattr(maintenance, "run", lambda server_id, *a, **k: ran.append(server_id))
    ticks = 0

    def clock():
        nonlocal ticks
        ticks += 1
        return datetime(2026, 11, 29, 5, 0, ticks % 60)

    async def scenario():
        task = asyncio.create_task(scheduler.run(lambda: {}, lambda inst: None, clock=clock, tick_s=0.01))
        while ticks < 10:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert ran == [sid]


def test_an_error_in_one_tick_does_not_end_the_loop(db, monkeypatch):
    calls = 0

    def failing(*args):
        nonlocal calls
        calls += 1
        raise RuntimeError("database locked")

    monkeypatch.setattr(maintenance, "run_due", failing)

    async def scenario():
        task = asyncio.create_task(scheduler.run(lambda: {}, lambda inst: None, tick_s=0.01))
        while calls < 3:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert calls >= 3


def test_the_panel_runs_the_loop_only_when_unattended(config_file, guard_real_paths, monkeypatch):
    from fastapi.testclient import TestClient

    import main
    with TestClient(main.app):
        assert main.app.state.scheduler is None
    monkeypatch.setenv("GAMEHUB_UNATTENDED", "1")
    with TestClient(main.app):
        task = main.app.state.scheduler
        assert task is not None and not task.done()
    assert task.cancelled() or task.done()


def test_each_tick_runs_the_daily_update_check(db, monkeypatch):
    # change panel-updates D3: the check rides on the same tick; it decides itself whether it is due.
    from core import updates
    seen = []
    monkeypatch.setattr(updates, "check_if_due", lambda now, cfg: seen.append((now, cfg)) or False)
    cfg = {"app": {}}
    moment = datetime(2026, 12, 1, 10, 0)

    async def scenario():
        task = asyncio.create_task(scheduler.run(lambda: cfg, lambda inst: None, clock=lambda: moment, tick_s=0.01))
        for _ in range(500):          # bounded: a failing test ends instead of hanging
            if not (len(seen) < 3):
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert seen and seen[0] == (moment, cfg)


def test_a_failing_update_check_does_not_stop_the_maintenance(db, monkeypatch):
    from core import updates
    ran = []
    monkeypatch.setattr(updates, "check_if_due", lambda now, cfg: (_ for _ in ()).throw(OSError("disk")))
    monkeypatch.setattr(maintenance, "run_due", lambda *a: ran.append(1) or [])

    async def scenario():
        task = asyncio.create_task(scheduler.run(lambda: {}, lambda inst: None, tick_s=0.01))
        for _ in range(500):          # bounded: a failing test ends instead of hanging
            if not (len(ran) < 3):
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert len(ran) >= 3
