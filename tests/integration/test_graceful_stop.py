"""Clean stop: Ctrl+Break first, the forced kill only after the grace period (spec server-lifecycle
"Stopping a server"; change unattended-servers D1, task 1.3)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import psutil
import pytest

import database
from core import game_runs, runtime
from core.runtime import State
from tests.helpers import wait_until
from tests.integration.test_game_runs import FakeDriver, _script

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"

# A game that ignores Ctrl+Break and has a child that ignores it too.
STUBBORN = ("import signal, subprocess, sys, time\n"
            "signal.signal(signal.SIGBREAK, lambda *a: print('close request ignored', flush=True))\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import signal, time; "
            "signal.signal(signal.SIGBREAK, lambda *a: None)\\nwhile True: time.sleep(0.1)'])\n"
            "print('child', child.pid, 'ready', flush=True)\n"
            "while True: time.sleep(0.1)\n")


@pytest.fixture
def server(db, tmp_path):
    install = tmp_path / "game"
    install.mkdir()
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    yield sid, install, tmp_path / "data"
    game_runs.reset()


def _state(sid):
    return runtime.get_runtime(sid, initial=State.STOPPED)


def _log(row) -> str:
    path = Path(row["run_log"])
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _start_ready(sid, install, data, command, ready: str):
    row = game_runs.start(sid, FakeDriver(command), str(install), {}, data)
    wait_until(lambda: "[console] " in _log(row) and ready in _log(row), timeout=30, message=f"'{ready}' printed")
    return row


def _tree(pid: int) -> list[psutil.Process]:
    proc = psutil.Process(pid)
    return [proc] + proc.children(recursive=True)


def _all_gone(procs) -> bool:
    return not any(p.is_running() for p in procs)


@pytest.mark.parametrize("unwatched", [False, True], ids=["watched", "after-panel-restart"])
def test_a_game_that_closes_when_asked_is_not_killed(server, unwatched):
    # Scenarios: Stop a running server; Game that closes when asked
    sid, install, data = server
    row = _start_ready(sid, install, data, [sys.executable, str(MOCK), "--on-break", "save"], "starting ===")
    procs = _tree(row["pid"])
    if unwatched:
        game_runs.forget()
    started = time.monotonic()
    answer = game_runs.stop(sid, grace_s=30)
    assert answer["state"] == "stopping"
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=30, message="stopped")
    assert time.monotonic() - started < 20, "it closed by itself, long before the grace period"
    assert _all_gone(procs)
    final = _state(sid)
    assert final["last_reason"] is None
    text = _log(row)
    assert "closed by itself" in text and "ended by force" not in text
    assert final["last_exit_code"] == 0
    if not unwatched:     # only a watched run copies the console into the run log
        assert "World saved" in text


@pytest.mark.parametrize("unwatched", [False, True], ids=["watched", "after-panel-restart"])
def test_a_game_that_ignores_the_request_is_ended_by_force_after_the_grace_period(server, unwatched):
    # Scenario: Game that ignores the request
    sid, install, data = server
    row = _start_ready(sid, install, data, _script(STUBBORN), "ready")
    wait_until(lambda: len(_tree(row["pid"])) >= 2, timeout=20, message="the child is running")
    procs = _tree(row["pid"])
    if unwatched:
        game_runs.forget()
    started = time.monotonic()
    game_runs.stop(sid, grace_s=2)
    time.sleep(1)     # within the grace period: still running, nobody killed it
    assert any(p.is_running() for p in procs)
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=30, message="stopped")
    assert time.monotonic() - started >= 2
    wait_until(lambda: _all_gone(procs), timeout=20, message="the game and its child are gone")
    assert _state(sid)["last_reason"] is None
    text = _log(row)
    assert "ended by force" in text and "closed by itself" not in text
    if not unwatched:
        assert "close request ignored" in text


def test_the_default_grace_period_is_the_drivers():
    from drivers.base import GameDriver
    assert GameDriver.stop_grace_s == 60
    assert game_runs.DEFAULT_GRACE_S == 60


@pytest.mark.parametrize("force", [False, True])
def test_a_recorded_pid_that_is_not_that_game_any_more_is_never_stopped(server, force):
    # Scenario: Process id reused by another program (the panel restarted, the pid was reused)
    sid, install, data = server
    other = game_runs.game_process.launch([sys.executable, "-c", "import time; time.sleep(120)"], cwd=str(install),
                                          console_log=install / "other.log")
    try:
        runtime.transition(sid, State.STARTING)
        runtime.transition(sid, State.RUNNING, pid=other.pid, pid_create_time=(other.create_time or 0) + 5,
                           exe=other.exe)
        game_runs.stop(sid, grace_s=1, force=force)
        wait_until(lambda: _state(sid)["state"] == "stopped", timeout=20, message="stopped")
        assert psutil.Process(other.pid).is_running(), "an unrelated process must never be stopped"
    finally:
        from core.processes import kill_tree
        kill_tree(other.pid, timeout=5)


def test_force_kills_at_once(server):
    # Deleting a server does not wait for the game to save.
    sid, install, data = server
    row = _start_ready(sid, install, data, _script(STUBBORN), "ready")
    procs = _tree(row["pid"])
    started = time.monotonic()
    game_runs.stop(sid, force=True)
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=20, message="stopped")
    assert time.monotonic() - started < 10
    wait_until(lambda: _all_gone(procs), timeout=20, message="gone")
    assert "ended by force" in _log(row)
