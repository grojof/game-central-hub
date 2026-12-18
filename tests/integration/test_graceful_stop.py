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


# --- The game's own close request (change bellwright-driver D3) ----------------------------------

class CloseDriver(FakeDriver):
    """A driver with its own close request: ``answer`` is what request_close returns (or raises),
    after ``delay`` seconds; when it returns True and ``quit_file`` is set, it creates that file,
    which the QUITTER game waits for."""

    def __init__(self, command, answer=True, delay=0.0, quit_file=None, env=None):
        super().__init__(command)
        self.answer, self.delay, self.quit_file, self.env = answer, delay, quit_file, env or {}
        self.calls: list[tuple[str, dict]] = []

    def get_start_environment(self, install_path, config):
        return self.env

    def request_close(self, install_path, run_env):
        self.calls.append((install_path, dict(run_env)))
        time.sleep(self.delay)
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer is True and self.quit_file is not None:
            Path(self.quit_file).write_text("quit", encoding="utf-8")
        return self.answer


def _quitter(quit_file: Path) -> list[str]:
    # Exits 0 when its quit file appears; Ctrl+Break ends it at once without saving (like Bellwright).
    return _script("import pathlib, sys, time\n"
                   f"p = pathlib.Path(r'{quit_file}')\n"
                   "print('ready', flush=True)\n"
                   "while not p.exists(): time.sleep(0.1)\n"
                   "print('World saved by request', flush=True)\n"
                   "sys.exit(0)\n")


@pytest.fixture
def breaks(monkeypatch):
    """The pids the panel sent Ctrl+Break to (the real signal is still sent)."""
    from core import console_signal
    sent: list[int] = []
    real = console_signal.send_break

    def record(pid):
        sent.append(pid)
        return real(pid)

    monkeypatch.setattr(console_signal, "send_break", record)
    return sent


def _start_with(sid, install, data, driver, ready="ready"):
    row = game_runs.start(sid, driver, str(install), {}, data)
    wait_until(lambda: ready in _log(row), timeout=30, message=f"'{ready}' printed")
    return row


def test_a_game_asked_in_its_own_way_gets_no_ctrl_break(server, breaks):
    # Scenario "Game with its own close request"
    sid, install, data = server
    quit_file = install / "quit"
    driver = CloseDriver(_quitter(quit_file), answer=True, quit_file=quit_file, env={"GAME_SECRET": "abc"})
    row = _start_with(sid, install, data, driver)
    game_runs.stop(sid, grace_s=30)
    final = _wait_state(sid)
    assert breaks == [] and final["last_exit_code"] == 0
    assert driver.calls == [(str(install), {"GAME_SECRET": "abc"})], "asked once, with the run's environment"
    text = _log(row)
    assert "Asked the game to save and close in its own way" in text
    assert "World saved by request" in text and "closed by itself" in text and "ended by force" not in text


@pytest.mark.parametrize("answer", [False, RuntimeError("connection refused")], ids=["refused", "raising"])
def test_a_request_that_is_not_accepted_falls_back_to_ctrl_break(server, breaks, answer):
    # Scenario "Its own close request fails"
    sid, install, data = server
    row = _start_with(sid, install, data, CloseDriver(_quitter(install / "quit"), answer=answer))
    game_runs.stop(sid, grace_s=30)
    _wait_state(sid)
    assert breaks == [row["pid"]]
    text = _log(row)
    assert "The game's own close request was not accepted; sending Ctrl+Break" in text
    assert "connection refused" not in text, "nothing the game or the driver said reaches the run log"


def test_an_accepted_request_for_a_game_that_stays_ends_in_force(server, breaks):
    # Scenario "Its own request accepted but the game stays"
    sid, install, data = server
    row = _start_with(sid, install, data, CloseDriver(_script(STUBBORN), answer=True))
    game_runs.stop(sid, grace_s=2)
    _wait_state(sid)
    assert breaks == []
    assert "ended by force" in _log(row)


def test_the_grace_period_counts_from_the_start_of_the_stop(server, breaks):
    # Scenario "The grace period counts from the start of the stop"
    sid, install, data = server
    _start_with(sid, install, data, CloseDriver(_script(STUBBORN), answer=True, delay=3))
    started = time.monotonic()
    game_runs.stop(sid, grace_s=5)
    _wait_state(sid)
    elapsed = time.monotonic() - started
    assert 5 <= elapsed < 7.5, f"forced {elapsed:.1f} s after the stop began"


def test_a_driver_without_its_own_way_gets_ctrl_break(server, breaks):
    # base class: request_close returns None
    sid, install, data = server
    row = _start_with(sid, install, data, CloseDriver([sys.executable, str(MOCK), "--on-break", "save"], answer=None),
                      ready="starting ===")
    game_runs.stop(sid, grace_s=30)
    _wait_state(sid)
    assert breaks == [row["pid"]]
    text = _log(row)
    assert "own way" not in text and "not accepted" not in text and "closed by itself" in text


def _wait_state(sid, state="stopped"):
    wait_until(lambda: _state(sid)["state"] == state, timeout=40, message=state)
    return _state(sid)
