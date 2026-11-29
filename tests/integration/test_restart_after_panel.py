"""Games start again after the panel or the machine restarts (spec server-lifecycle; change
unattended-servers D3, task 3.3), and a stop the panel did not finish is finished."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import psutil
import pytest

import database
from core import game_runs, reconcile, runtime, server_service
from core.processes import kill_tree
from core.runtime import State
from tests.helpers import wait_until
from tests.integration.test_game_runs import FakeDriver, _script
from tests.integration.test_graceful_stop import STUBBORN

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"


@pytest.fixture
def env(db, tmp_path, monkeypatch):
    install = tmp_path / "game"
    install.mkdir()
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    monkeypatch.setattr(server_service, "_guard", server_service.CrashGuard())
    cfg = {"paths": {"data": str(tmp_path / "data")}, "app": {"manage_firewall": False}}
    yield sid, install, cfg
    game_runs.reset()


def _state(sid):
    return runtime.get_runtime(sid, initial=State.STOPPED)


def _panel_restart(driver, cfg):
    """What the panel does when it starts again: reconcile, then start the games that ended."""
    game_runs.forget()
    report = reconcile.reconcile(cfg["paths"]["data"], lambda inst: driver)
    threads = server_service.restart_after_panel(report.ended, cfg, lambda inst: driver)
    for thread in threads:
        thread.join(timeout=60)
    return report


def test_a_game_that_ended_while_the_panel_was_down_is_started_again(env):
    # Scenario: Machine restarted by Windows Update
    sid, install, cfg = env
    driver = FakeDriver([sys.executable, str(MOCK)])
    first = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    game_runs.forget()
    kill_tree(first["pid"])                       # the machine went down with it
    report = _panel_restart(driver, cfg)
    assert report.ended == [sid]
    row = _state(sid)
    assert row["state"] == "running" and row["pid"] != first["pid"]
    assert row["restart_note"]["key"] == "restart.after_panel"


def test_a_game_still_running_is_reattached_and_not_started_twice(env):
    # Scenario: Panel restarted while the game kept running
    sid, install, cfg = env
    driver = FakeDriver([sys.executable, str(MOCK)])
    first = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    report = _panel_restart(driver, cfg)
    assert report.reattached == [sid] and report.ended == []
    row = _state(sid)
    assert row["state"] == "running" and row["pid"] == first["pid"] and row["restart_note"] is None
    assert game_runs.is_watched(sid)


def test_with_automatic_restart_off_it_stays_crashed(env):
    sid, install, cfg = env
    database.update_instance_settings_sync(sid, auto_restart=0)
    driver = FakeDriver([sys.executable, str(MOCK)])
    first = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    game_runs.forget()
    kill_tree(first["pid"])
    _panel_restart(driver, cfg)
    assert _state(sid)["state"] == "crashed" and _state(sid)["restart_note"] is None


def test_a_stop_the_panel_did_not_finish_is_finished_after_it_restarts(env):
    sid, install, cfg = env
    driver = FakeDriver(_script(STUBBORN))
    driver.stop_grace_s = 1
    row = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    wait_until(lambda: "ready" in Path(row["run_log"]).read_text(encoding="utf-8"), timeout=30, message="ready")
    game_runs.forget()
    runtime.transition(sid, State.STOPPING, stop_requested=True)     # the panel died while stopping it
    started = time.monotonic()
    report = _panel_restart(driver, cfg)
    assert report.reattached == [sid]
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=30, message="stopped")
    assert time.monotonic() - started >= 1
    assert not psutil.pid_exists(row["pid"]) or not psutil.Process(row["pid"]).is_running()
    assert "ended by force" in Path(row["run_log"]).read_text(encoding="utf-8")
