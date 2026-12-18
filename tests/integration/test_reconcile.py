"""Reconciliation when the panel starts (spec server-lifecycle "Reconciliation on panel start",
game-install-jobs "Interrupted jobs are recorded"; design D11)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest
from sqlalchemy import update

import database
from core import game_runs, jobs, reconcile, runtime
from core.db_schema import jobs as jobs_table
from core.processes import kill_tree
from core.runtime import State
from tests.helpers import wait_until
from tests.integration.test_game_runs import FakeDriver, _script

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"
FAKE_STEAMCMD = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"


@pytest.fixture
def env(db, tmp_path):
    install = tmp_path / "game"
    install.mkdir()
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    spawned: list[subprocess.Popen] = []
    yield sid, install, tmp_path / "data", spawned
    game_runs.reset()
    for proc in spawned:   # kill and reap, so no Popen is left with a running process
        kill_tree(proc.pid, timeout=5)
        proc.wait(timeout=30)


def _state(sid):
    return runtime.get_runtime(sid, initial=State.STOPPED)


def _restart_panel(driver, data):
    """What a panel restart does: the old watchers are gone, the new panel reconciles."""
    game_runs.forget()
    return reconcile.reconcile(data, lambda instance: driver)


def _owner(job_id: int, proc: psutil.Process) -> None:
    with database.get_engine().begin() as conn:
        conn.execute(update(jobs_table).where(jobs_table.c.id == job_id)
                     .values(owner_pid=proc.pid, owner_create_time=proc.create_time()))


def test_a_game_still_running_is_reattached_stoppable_and_followed(env):
    # Scenario: Game still running after a panel restart
    sid, install, data, _ = env
    body = ("import time\n"
            "while True:\n"
            "    print('tick', time.time(), flush=True); time.sleep(0.2)\n")
    driver = FakeDriver(_script(body))
    row = game_runs.start(sid, driver, str(install), {}, data)
    pid = row["pid"]
    report = _restart_panel(driver, data)
    assert report.reattached == [sid]
    assert game_runs.is_watched(sid) and _state(sid)["state"] == "running" and _state(sid)["pid"] == pid
    run_log = Path(row["run_log"])
    size = run_log.stat().st_size
    wait_until(lambda: run_log.stat().st_size > size + 20, timeout=15, message="new output in the run log")
    game_runs.stop(sid)
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=20, message="stopped")
    wait_until(lambda: not psutil.pid_exists(pid), timeout=15, message="the game to end")


def test_a_game_that_ended_while_the_panel_was_down_is_crashed(env):
    # Scenario: Game ended while the panel was down
    sid, install, data, _ = env
    driver = FakeDriver([sys.executable, str(MOCK)])
    row = game_runs.start(sid, driver, str(install), {}, data)
    game_runs.forget()
    kill_tree(row["pid"])
    report = reconcile.reconcile(data, lambda instance: driver)
    state = _state(sid)
    assert report.ended == [sid]
    assert state["state"] == "crashed" and state["last_reason"]["key"] == "exit.ended_while_panel_down"
    assert state["last_exit_code"] is None


def test_a_reused_pid_is_not_adopted_or_stopped(env):
    # Scenario: Process id reused by another program
    sid, install, data, spawned = env
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    spawned.append(other)
    runtime.transition(sid, State.STARTING)
    runtime.transition(sid, State.RUNNING, pid=other.pid, pid_create_time=psutil.Process(other.pid).create_time() - 3600,
                       exe=sys.executable)
    reconcile.reconcile(data, lambda instance: FakeDriver(None))
    assert _state(sid)["state"] == "crashed" and not game_runs.is_watched(sid)
    assert other.poll() is None, "an unrelated process must never be stopped"


def test_an_install_interrupted_by_a_panel_restart(env, tmp_path, monkeypatch):
    # Scenario: Panel restarted during an install
    sid, install, data, spawned = env
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead_proc = psutil.Process(dead.pid)
    job = jobs.start_job(jobs.create_job(sid, "install")["id"])
    _owner(job["id"], dead_proc)
    dead.wait(timeout=30)
    runtime.transition(sid, State.INSTALLING)
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({"runs": [{"hang": True}]}), encoding="utf-8")
    steam_dir = tmp_path / "steamcmd"
    steam_dir.mkdir()
    stray = subprocess.Popen([sys.executable, str(FAKE_STEAMCMD), "+force_install_dir", str(install), "+login",
                              "anonymous", "+app_update", "1007", "+quit"], cwd=steam_dir,
                             env={**os.environ, "FAKE_STEAMCMD_SCENARIO": str(scenario)})
    spawned.append(stray)
    report = reconcile.reconcile(data, lambda instance: FakeDriver(None))
    assert report.interrupted == [job["id"]]
    assert jobs.get_job(job["id"])["status"] == "interrupted"
    assert jobs.get_job(job["id"])["result"]["key"] == "job.interrupted"
    stray.wait(timeout=30)   # killed by the reconciliation
    assert _state(sid)["state"] in ("stopped", "not_installed")
    assert jobs.create_job(sid, "install")["status"] == "queued"


def test_an_install_from_a_live_manage_py_is_left_alone(env, tmp_path):
    # Scenario: Install from manage.py still running
    sid, install, data, spawned = env
    cli = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    spawned.append(cli)
    job = jobs.start_job(jobs.create_job(sid, "install", owner_kind="cli")["id"])
    _owner(job["id"], psutil.Process(cli.pid))
    runtime.transition(sid, State.INSTALLING)
    report = reconcile.reconcile(data, lambda instance: FakeDriver(None))
    assert report.interrupted == []
    assert jobs.get_job(job["id"])["status"] == "running"
    assert _state(sid)["state"] == "installing"


def test_old_logs_are_removed_when_the_panel_starts(env):
    # Scenario: Old logs are removed
    sid, install, data, _ = env
    old = data / "jobs" / "1.log"
    old.parent.mkdir(parents=True)
    old.write_text("x", encoding="utf-8")
    month_ago = time.time() - 31 * 86400
    os.utime(old, (month_ago, month_ago))
    report = reconcile.reconcile(data, lambda instance: FakeDriver(None))
    assert not old.exists() and old in report.logs_removed


def test_reconciling_an_empty_database_does_nothing(db, tmp_path):
    report = reconcile.reconcile(tmp_path / "data", lambda instance: None)
    assert (report.reattached, report.ended, report.interrupted) == ([], [], [])


def test_launch_requests_left_by_a_panel_that_died_are_removed(env):
    # A WMI launch request may hold a game's secrets (change bellwright-driver D2): one left behind
    # by a panel that died mid-launch is deleted when the panel starts, whatever its age.
    sid, install, data, _ = env
    leftover = data / "runs" / str(sid) / "launch-0123abcd.json"
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_text('{"env": {"GAME_SECRET": "abc123"}}', encoding="utf-8")
    keep = data / "runs" / str(sid) / "notes.json"
    keep.write_text("{}", encoding="utf-8")
    reconcile.reconcile(data, lambda instance: FakeDriver(None))
    assert not leftover.exists() and keep.exists()


# --- The game's own close request after a panel restart (change bellwright-driver D3) ------------

def _ready(row, text="ready", timeout=30):
    from tests.helpers import wait_until
    wait_until(lambda: Path(row["run_log"]).exists() and text in Path(row["run_log"]).read_text(encoding="utf-8"),
               timeout=timeout, message=f"'{text}' printed")


def test_a_game_from_before_the_restart_is_asked_with_its_stored_environment(env, monkeypatch):
    # Scenario "Stopped after a panel restart"
    from tests.helpers import wait_until
    from tests.integration.test_graceful_stop import CloseDriver, _quitter
    sid, install, data, _ = env
    sent = []
    monkeypatch.setattr(game_runs.console_signal, "send_break", lambda pid: sent.append(pid) or True)
    quit_file = install / "quit"
    driver = CloseDriver(_quitter(quit_file), answer=True, quit_file=quit_file, env={"GAME_SECRET": "abc"})
    row = game_runs.start(sid, driver, str(install), {}, data)
    _ready(row)
    report = _restart_panel(driver, data)
    assert sid in report.reattached
    game_runs.stop(sid, grace_s=30)
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=40, message="stopped")
    assert driver.calls == [(str(install), {"GAME_SECRET": "abc"})] and sent == []
    assert _state(sid)["last_exit_code"] == 0


def test_a_stop_cut_by_a_panel_restart_gets_no_ctrl_break(env, monkeypatch):
    # Scenario "Panel restarted in the middle of a stop": the game may be saving
    from tests.helpers import wait_until
    from tests.integration.test_graceful_stop import STUBBORN, CloseDriver
    from tests.integration.test_game_runs import _script
    sid, install, data, _ = env
    sent = []
    monkeypatch.setattr(game_runs.console_signal, "send_break", lambda pid: sent.append(pid) or True)
    driver = CloseDriver(_script(STUBBORN), answer=False, env={"GAME_SECRET": "abc"})
    driver.stop_grace_s = 3
    row = game_runs.start(sid, driver, str(install), {}, data)
    _ready(row)
    game_runs.forget()
    runtime.transition(sid, State.STOPPING, stop_requested=True)    # the panel went down mid-stop
    started = time.monotonic()
    reconcile.reconcile(data, lambda instance: driver)
    wait_until(lambda: _state(sid)["state"] == "stopped", timeout=40, message="stopped")
    assert sent == [], "no Ctrl+Break: the game may be saving"
    assert time.monotonic() - started >= 3, "it got its grace period"
    assert len(driver.calls) == 1 and "ended by force" in Path(row["run_log"]).read_text(encoding="utf-8")
