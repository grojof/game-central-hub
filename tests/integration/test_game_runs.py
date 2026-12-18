"""Starting, stopping and watching game runs with real processes (spec server-lifecycle, design
D6-D8, D10; tasks 6.4-6.5)."""

from __future__ import annotations

import re
import sys
import threading
from pathlib import Path

import psutil
import pytest

import database
from core import game_runs, jobs, messages, runtime
from core.runtime import State
from tests.helpers import wait_until

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2} ")


class FakeDriver:
    driver_name = "fake"
    steam_app_id = None
    server_executable = None

    def __init__(self, command, log_path=None):
        self.command, self.log_path = command, log_path

    def get_start_command(self, install_path, config):
        if self.command is None:
            raise FileNotFoundError("fake_server.exe not found in the install folder")
        return self.command

    def get_log_path(self, install_path):
        return self.log_path

    def pre_start(self, install_path):
        pass


def _script(body: str) -> list[str]:
    return [sys.executable, "-c", body]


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


def _wait_state(sid, state, timeout=20):
    wait_until(lambda: _state(sid)["state"] == state, timeout=timeout, message=f"state {state}")
    return _state(sid)


# --- 6.4: output capture, run logs, crash capture --------------------------------------------

def test_console_and_game_log_lines_reach_the_run_log_with_timestamps(server):
    sid, install, data = server
    game_log = install / "logs" / "game.log"
    body = ("import sys, time, pathlib\n"
            f"p = pathlib.Path(r'{game_log}'); p.parent.mkdir(exist_ok=True)\n"
            "print('hello from the console', flush=True)\n"
            "p.write_text('hello from the game log\\n')\n"
            "time.sleep(60)\n")
    row = game_runs.start(sid, FakeDriver(_script(body), str(game_log)), str(install), {}, data)
    assert row["state"] == "running" and row["pid"] and row["run_log"]
    run_log = Path(row["run_log"])
    # (The "Starting:" line quotes the script, so wait for the lines tagged with their source.)
    wait_until(lambda: run_log.exists() and "[game-log] hello from the game log" in run_log.read_text(encoding="utf-8")
               and "[console] hello from the console" in run_log.read_text(encoding="utf-8"), timeout=20,
               message="both sources in the run log")
    lines = run_log.read_text(encoding="utf-8").splitlines()
    assert lines and all(STAMP.match(line) for line in lines), "every line of the run log has a timestamp"


def test_a_log_file_the_game_recreates_is_read_from_its_first_line(server):
    # Scenario: Log file the game recreates
    sid, install, data = server
    game_log = install / "game.log"
    game_log.write_text("OLD line from a previous run\n", encoding="utf-8")
    body = ("import time, pathlib, os\n"
            f"p = pathlib.Path(r'{game_log}')\n"
            "os.remove(p); time.sleep(0.3)\n"
            "p.write_text('NEW first line\\nNEW second line\\n')\n"
            "time.sleep(60)\n")
    row = game_runs.start(sid, FakeDriver(_script(body), str(game_log)), str(install), {}, data)
    run_log = Path(row["run_log"])
    wait_until(lambda: run_log.exists() and "NEW second line" in run_log.read_text(encoding="utf-8"), timeout=20,
               message="the new log file in the run log")
    text = run_log.read_text(encoding="utf-8")
    assert "NEW first line" in text and "OLD line" not in text


def test_an_existing_log_file_is_followed_from_where_this_run_starts(server):
    sid, install, data = server
    game_log = install / "game.log"
    game_log.write_text("from yesterday\n", encoding="utf-8")
    body = ("import time\n"
            f"open(r'{game_log}', 'a').write('appended today\\n')\n"
            "time.sleep(60)\n")
    row = game_runs.start(sid, FakeDriver(_script(body), str(game_log)), str(install), {}, data)
    run_log = Path(row["run_log"])
    wait_until(lambda: run_log.exists() and "appended today" in run_log.read_text(encoding="utf-8"), timeout=20,
               message="the appended line")
    assert "from yesterday" not in run_log.read_text(encoding="utf-8")


def test_a_game_that_fails_within_a_second_keeps_its_error(server):
    # Scenario: Game fails within a second
    sid, install, data = server
    game_runs.start(sid, FakeDriver(_script("print('Error: bind failed on port 15637'); raise SystemExit(1)")),
                    str(install), {}, data)
    row = _wait_state(sid, "crashed")
    assert row["last_exit_code"] == 1
    assert any("bind failed" in line for line in row["last_lines"])
    assert row["last_reason"]["key"] == "exit.generic_error"


def test_a_game_exiting_with_minus_one_is_crashed_with_reason_and_last_lines(server):
    # Scenario: Game exits with -1 (4294967295), the Enshrouded case
    sid, install, data = server
    body = ("import sys\n"
            "for i in range(80): print(f'line {i}')\n"
            "print('Internal Error: user groups passwords must be unique', flush=True)\n"
            "sys.exit(-1)\n")
    game_runs.start(sid, FakeDriver(_script(body)), str(install), {}, data)
    row = _wait_state(sid, "crashed")
    assert row["last_exit_code"] == 4294967295
    assert row["last_reason"]["key"] == "exit.game_error"
    assert len(row["last_lines"]) == 50
    assert row["last_lines"][-1].endswith("Internal Error: user groups passwords must be unique")
    assert row["last_exit_at"]


def test_the_log_of_a_crashed_run_has_the_output_and_the_reason(server):
    # Scenario: Log of a crashed run
    sid, install, data = server
    row = game_runs.start(sid, FakeDriver(_script("print('about to fail'); raise SystemExit(-1)")),
                          str(install), {}, data)
    _wait_state(sid, "crashed")
    text = Path(row["run_log"]).read_text(encoding="utf-8")
    assert "about to fail" in text
    assert messages.render(messages.message("exit.game_error")) in text


# --- 6.5: start and stop through the state machine -------------------------------------------

def test_start_an_installed_server(server):
    # Scenario: Start an installed server
    sid, install, data = server
    row = game_runs.start(sid, FakeDriver([sys.executable, str(MOCK)]), str(install), {}, data)
    assert row["state"] == "running"
    assert psutil.Process(row["pid"]).is_running()
    assert row["pid_create_time"] and row["exe"] and row["started_at"]


def test_stop_a_running_server_is_not_a_crash(server):
    # Scenario: Stop a running server
    sid, install, data = server
    row = game_runs.start(sid, FakeDriver([sys.executable, str(MOCK)]), str(install), {}, data)
    pid = row["pid"]
    stopped = game_runs.stop(sid)
    assert stopped["state"] in ("stopping", "stopped")
    row = _wait_state(sid, "stopped")
    assert not psutil.pid_exists(pid) or not psutil.Process(pid).is_running()
    assert row["last_reason"] is None and row["stop_requested"] is True


def test_start_a_server_that_is_not_installed_is_refused(server):
    # Scenario: Start a server that is not installed
    sid, install, data = server
    runtime.transition(sid, State.NOT_INSTALLED)
    with pytest.raises(game_runs.StartRefused) as excinfo:
        game_runs.start(sid, FakeDriver([sys.executable, str(MOCK)]), str(install), {}, data)
    assert "install" in messages.render(excinfo.value.message).lower()
    assert _state(sid)["state"] == "not_installed"


def test_two_starts_at_the_same_time_launch_one_game(server):
    # Scenario: Start an already running server (including two requests at the same time)
    sid, install, data = server
    driver = FakeDriver([sys.executable, str(MOCK)])
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def attempt():
        barrier.wait()
        try:
            game_runs.start(sid, driver, str(install), {}, data)
            outcomes.append("started")
        except game_runs.StartRefused:
            outcomes.append("refused")

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(outcomes) == ["refused", "started"]
    with pytest.raises(game_runs.StartRefused):
        game_runs.start(sid, driver, str(install), {}, data)
    mocks = [p for p in psutil.process_iter(["cmdline"]) if str(MOCK) in " ".join(p.info["cmdline"] or [])]
    assert len({p.pid for p in mocks if p.pid == _state(sid)["pid"]}) == 1


def test_start_during_an_install_is_refused(server):
    # Scenario: Start during an install
    sid, install, data = server
    jobs.create_job(sid, "update")
    with pytest.raises(game_runs.StartRefused) as excinfo:
        game_runs.start(sid, FakeDriver([sys.executable, str(MOCK)]), str(install), {}, data)
    assert "in progress" in messages.render(excinfo.value.message)
    assert _state(sid)["state"] == "stopped"


def test_an_executable_that_cannot_be_launched_leaves_the_server_crashed_with_the_reason(server):
    # Scenario: Executable cannot be launched
    sid, install, data = server
    row = game_runs.start(sid, FakeDriver(None), str(install), {}, data)
    assert row["state"] == "crashed"
    assert row["last_reason"]["key"] == "exit.launch_failed"
    assert "fake_server.exe" in messages.render(row["last_reason"])


# --- Environment a driver gives its game (change bellwright-driver D2) ----------------------

class EnvDriver(FakeDriver):
    def __init__(self, command, env):
        super().__init__(command)
        self.env = env

    def get_start_environment(self, install_path, config):
        return self.env


def test_the_driver_environment_reaches_the_game_and_only_its_names_are_logged(server):
    # Scenarios "Variables reach the game", "Values are never logged"
    sid, install, data = server
    seen = install / "seen.txt"
    body = f"import os, pathlib, time; pathlib.Path(r'{seen}').write_text(os.environ['GAME_SECRET']); time.sleep(60)"
    row = game_runs.start(sid, EnvDriver(_script(body), {"GAME_SECRET": "abc123"}), str(install), {}, data)
    assert row["state"] == "running"
    wait_until(lambda: seen.exists() and seen.read_text() == "abc123", timeout=20)
    run_log = Path(_state(sid)["run_log"]).read_text(encoding="utf-8")
    assert "GAME_SECRET" in run_log and "abc123" not in run_log


def test_an_invalid_driver_environment_is_a_launch_failure(server):
    sid, install, data = server
    row = game_runs.start(sid, EnvDriver(_script("pass"), {"BAD=NAME": "x"}), str(install), {}, data)
    assert row["state"] == "crashed" and row["last_reason"]["key"] == "exit.launch_failed"


def test_the_run_environment_is_kept_while_it_runs_and_cleared_when_it_ends(server):
    # Requirement "Environment variables a driver gives reach the game": kept with the run, so the
    # game can be asked to close after a panel restart, and not kept after it.
    sid, install, data = server
    row = game_runs.start(sid, EnvDriver(_script("import time; time.sleep(60)"), {"GAME_SECRET": "abc123"}),
                          str(install), {}, data)
    assert row["state"] == "running"
    assert game_runs.run_env(_state(sid)) == {"GAME_SECRET": "abc123"}
    game_runs.stop(sid, grace_s=1)
    assert game_runs.run_env(_wait_state(sid, "stopped")) == {} and _state(sid)["run_env"] is None


def test_a_crashed_run_does_not_keep_its_environment(server):
    sid, install, data = server
    game_runs.start(sid, EnvDriver(_script("import sys, time; time.sleep(0.5); sys.exit(3)"), {"GAME_SECRET": "x"}),
                    str(install), {}, data)
    assert _wait_state(sid, "crashed")["run_env"] is None
