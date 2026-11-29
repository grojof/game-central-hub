"""Automatic restart after a crash, with real processes (spec server-lifecycle "Automatic restart
after a crash"; change unattended-servers D2, task 3.1)."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

import database
from core import game_runs, messages, runtime, server_service
from core.runtime import State
from tests.helpers import wait_until
from tests.integration.test_game_runs import FakeDriver, _script

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"


class Hook:
    """game_runs.on_crash for the tests: runs the panel's automatic restart and counts the calls."""

    def __init__(self, cfg, driver):
        self.cfg, self.driver = cfg, driver
        self.calls = 0
        self.done = threading.Event()

    def __call__(self, server_id: int) -> None:
        self.calls += 1
        try:
            server_service.auto_restart(server_id, self.cfg, lambda inst: self.driver)
        finally:
            self.done.set()


@pytest.fixture
def env(db, tmp_path, monkeypatch):
    install = tmp_path / "game"
    install.mkdir()
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    monkeypatch.setattr(server_service, "RESTART_DELAY_S", 0.3)
    monkeypatch.setattr(server_service, "_guard", server_service.CrashGuard())
    cfg = {"paths": {"data": str(tmp_path / "data")}, "app": {"manage_firewall": False}}
    yield sid, install, cfg
    game_runs.on_crash = None
    game_runs.reset()


def _hook(cfg, driver) -> Hook:
    hook = Hook(cfg, driver)
    game_runs.on_crash = hook
    return hook


def _state(sid):
    return runtime.get_runtime(sid, initial=State.STOPPED)


def _crash_once(marker: Path) -> list[str]:
    """Exits with code 3 the first time, then keeps running."""
    return _script("import pathlib, sys, time\n"
                   f"m = pathlib.Path(r'{marker}')\n"
                   "if not m.exists():\n"
                   "    m.write_text('crashed'); time.sleep(0.3); sys.exit(3)\n"
                   "while True: time.sleep(0.1)\n")


def test_a_crashed_game_is_running_again_and_the_page_says_why(env):
    # Scenario: Crash with automatic restart on
    sid, install, cfg = env
    driver = FakeDriver(_crash_once(install / "crashed.txt"))
    _hook(cfg, driver)
    first = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    wait_until(lambda: _state(sid)["state"] == "running" and _state(sid)["pid"] != first["pid"]
               and _state(sid)["restart_note"], timeout=30, message="running again with a note")
    note = _state(sid)["restart_note"]
    assert note["key"] == "restart.done"
    assert note["params"]["reason"]["key"].startswith("exit.")
    assert "3" in messages.render(note)


def test_a_crash_loop_gives_up_after_three_crashes(env):
    # Scenario: Crash loop
    sid, install, cfg = env
    driver = FakeDriver(_script("import sys, time\ntime.sleep(0.3)\nsys.exit(5)\n"))
    hook = _hook(cfg, driver)
    game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    wait_until(lambda: (_state(sid)["restart_note"] or {}).get("key") == "restart.gave_up", timeout=60,
               message="automatic restart gave up")
    row = _state(sid)
    assert row["state"] == "crashed"
    assert hook.calls == 3
    assert row["restart_note"]["params"]["count"] == 3


def test_with_automatic_restart_off_it_stays_crashed(env):
    # Scenario: Automatic restart off
    sid, install, cfg = env
    database.update_instance_settings_sync(sid, auto_restart=0)
    driver = FakeDriver(_crash_once(install / "crashed.txt"))
    hook = _hook(cfg, driver)
    game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    assert hook.done.wait(30)
    assert _state(sid)["state"] == "crashed" and _state(sid)["restart_note"] is None


def test_a_server_the_operator_stopped_is_not_started_again(env):
    # Scenario: Stopped by the operator
    sid, install, cfg = env
    driver = FakeDriver([sys.executable, str(MOCK)])
    hook = _hook(cfg, driver)
    game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    game_runs.stop(sid, grace_s=10)
    wait_until(lambda: _state(sid)["state"] == "stopped" and not game_runs.is_watched(sid), timeout=30,
               message="stopped and no longer watched")
    assert hook.calls == 0


def test_an_operator_start_during_the_delay_wins(env, monkeypatch):
    sid, install, cfg = env
    monkeypatch.setattr(server_service, "RESTART_DELAY_S", 3)
    driver = FakeDriver(_crash_once(install / "crashed.txt"))
    hook = _hook(cfg, driver)
    game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    wait_until(lambda: _state(sid)["state"] == "crashed", timeout=30, message="crashed")
    mine = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])   # the operator
    assert hook.done.wait(30)
    row = _state(sid)
    assert row["state"] == "running" and row["pid"] == mine["pid"]
    assert row["restart_note"] is None


def test_a_server_deleted_during_the_delay_is_not_started(env, monkeypatch):
    sid, install, cfg = env
    monkeypatch.setattr(server_service, "RESTART_DELAY_S", 1)
    driver = FakeDriver(_crash_once(install / "crashed.txt"))
    deleted = threading.Event()

    def hook(server_id):
        try:
            server_service.auto_restart(server_id, cfg, lambda inst: driver)
        finally:
            deleted.set()

    game_runs.on_crash = hook
    game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    wait_until(lambda: _state(sid)["state"] == "crashed", timeout=30, message="crashed")
    database.delete_instance_sync(sid)
    assert deleted.wait(30)
    assert database.get_instance_sync(sid) is None
    assert not game_runs.is_watched(sid)


def test_a_server_deleted_right_after_it_crashed_is_left_alone(env, monkeypatch):
    # The race CI found: the instance is read, then the server (and its runtime row) is deleted
    # before the runtime is read. Nothing may escape the restart thread.
    sid, install, cfg = env
    runtime.transition(sid, State.STARTING)
    runtime.transition(sid, State.RUNNING)
    runtime.transition(sid, State.CRASHED)
    real = database.get_instance_sync
    calls = []

    def read_then_delete(server_id):
        inst = real(server_id)
        if not calls:
            database.delete_instance_sync(server_id)
        calls.append(server_id)
        return inst

    monkeypatch.setattr(database, "get_instance_sync", read_then_delete)
    server_service.auto_restart(sid, cfg, lambda inst: FakeDriver([sys.executable, str(MOCK)]))
    assert real(sid) is None
    assert not game_runs.is_watched(sid)


def test_a_manual_start_or_stop_clears_the_note(env):
    sid, install, cfg = env
    note = messages.message("restart.after_panel", at="2026-11-29T05:00:00+00:00")
    runtime.update_fields(sid, restart_note=note)
    driver = FakeDriver([sys.executable, str(MOCK)])
    game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    assert _state(sid)["restart_note"] is None
    runtime.update_fields(sid, restart_note=note)
    game_runs.stop(sid, grace_s=10)
    assert _state(sid)["restart_note"] is None
