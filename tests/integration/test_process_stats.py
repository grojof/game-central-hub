"""CPU and memory of a running game, only from the process the panel verified (spec panel-ui
"Server cards with live figures", design D5). Real processes; no fixed sleeps."""

from __future__ import annotations

import subprocess
import sys

import psutil
import pytest

from core import process_stats
from core.processes import kill_tree
from tests.helpers import wait_until

pytestmark = pytest.mark.integration

# The child writes its 80 MB (an untouched bytearray would not count as used memory on Windows).
BUSY = ("import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'x = bytearray(80 * 1024 * 1024); "
        "x[::4096] = bytes([1]) * len(range(0, len(x), 4096)); import time; time.sleep(600)'])\n"
        "end = time.time() + 600\n"
        "while time.time() < end: pass\n")


@pytest.fixture
def game():
    proc = subprocess.Popen([sys.executable, "-c", BUSY])
    try:   # cleaned up even if the setup wait fails: never leave busy processes behind
        ps = psutil.Process(proc.pid)
        # (A venv's python.exe is a launcher: the script and its child are descendants, not children.)
        wait_until(lambda: any(c.memory_info().rss > 80 * 1024 * 1024 for c in ps.children(recursive=True)),
                   timeout=20, message="the child process holding its 80 MB")
        yield {"state": "running", "pid": proc.pid, "pid_create_time": ps.create_time(), "exe": ps.exe()}
    finally:
        kill_tree(proc.pid, timeout=10)
        proc.wait(timeout=30)
        process_stats.reset()


def test_a_running_game_reports_cpu_and_memory_including_its_children(game):
    # Scenario: Running server
    first = process_stats.figures(game)
    assert first is not None and first["memory_bytes"] > 80 * 1024 * 1024     # the child's 80 MB count
    # CPU needs two samples of the same process objects: the next polls report the busy loop.
    later = wait_until(lambda: (f := process_stats.figures(game)) and f["cpu_percent"] > 0 and f, timeout=15,
                       message="a CPU figure")
    assert 0 < later["cpu_percent"] <= 100


@pytest.mark.parametrize("state", ["stopped", "crashed", "not_installed", "installing"])
def test_no_figures_when_the_game_is_not_running(game, state):
    # Scenario: Stopped server
    assert process_stats.figures({**game, "state": state}) is None


def test_no_figures_for_a_process_that_is_not_the_recorded_one(game):
    assert process_stats.figures({**game, "pid_create_time": game["pid_create_time"] + 30}) is None
    assert process_stats.figures({**game, "pid": None}) is None


def test_ended_processes_are_forgotten(game):
    process_stats.figures(game)
    kill_tree(game["pid"], timeout=10)
    wait_until(lambda: not psutil.pid_exists(game["pid"]), timeout=15, message="the game to end")
    assert process_stats.figures(game) is None
    assert process_stats.cached() == 0
