"""Watching game processes the panel did not start directly (design D7): exit codes through the
Windows API, and identity checks so a reused pid is never adopted or killed."""

from __future__ import annotations

import sys
from pathlib import Path

import psutil
import pytest

from core import game_process, process_watch
from core.process_watch import Identity
from core.processes import kill_tree
from tests.helpers import wait_until

pytestmark = pytest.mark.integration

MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"


@pytest.fixture
def launched(tmp_path):
    started: list[int] = []

    def launch(command):
        info = game_process.launch(command, cwd=tmp_path, console_log=tmp_path / "console.log")
        started.append(info.pid)
        return Identity(info.pid, info.create_time, info.exe)

    yield launch
    for pid in started:
        kill_tree(pid, timeout=5)


@pytest.mark.parametrize("code, expected", [(77, 77), (-1, 4294967295)])
def test_the_exit_code_of_a_detached_game_is_read(launched, code, expected):
    identity = launched([sys.executable, "-c", f"import sys, time; time.sleep(0.5); sys.exit({code})"])
    handle = process_watch.open_verified(identity)
    assert handle is not None
    try:
        assert handle.wait(timeout=30) is True
        assert handle.exit_code() == expected
    finally:
        handle.close()


def test_a_running_process_reports_no_exit_code_yet(launched):
    identity = launched([sys.executable, str(MOCK)])
    handle = process_watch.open_verified(identity)
    try:
        assert handle.wait(timeout=0.2) is False
        assert handle.exit_code() is None
    finally:
        handle.close()


def test_identity_needs_pid_creation_time_and_executable(launched):
    # Scenario: Process id reused by another program
    identity = launched([sys.executable, str(MOCK)])
    assert process_watch.matches(identity)
    assert not process_watch.matches(Identity(identity.pid, identity.create_time + 5, identity.exe))
    assert not process_watch.matches(Identity(identity.pid, identity.create_time, "C:\\Windows\\notepad.exe"))
    assert process_watch.open_verified(Identity(identity.pid, identity.create_time + 5, identity.exe)) is None


def test_a_process_that_no_longer_exists_does_not_match(launched):
    identity = launched([sys.executable, "-c", "pass"])
    wait_until(lambda: not psutil.pid_exists(identity.pid), timeout=15, message="the process to end")
    assert not process_watch.matches(identity)
    assert process_watch.open_verified(identity) is None


def test_stopping_a_verified_process_kills_it_and_its_children(launched, tmp_path):
    # Scenario: Stop a running server (process side)
    pid_file = tmp_path / "child.pid"
    code = ("import subprocess, sys, time, pathlib\n"
            "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
            f"pathlib.Path(r'{pid_file}').write_text(str(c.pid))\n"
            "time.sleep(600)\n")
    identity = launched([sys.executable, "-c", code])
    wait_until(lambda: pid_file.exists() and pid_file.read_text(), timeout=15, message="the child pid")
    child = int(pid_file.read_text())
    assert process_watch.stop(identity) is True
    wait_until(lambda: not psutil.pid_exists(identity.pid) and not psutil.pid_exists(child), timeout=15,
               message="the game and its child to end")


def test_a_process_whose_identity_does_not_match_is_never_stopped(launched):
    identity = launched([sys.executable, str(MOCK)])
    impostor = Identity(identity.pid, identity.create_time + 5, identity.exe)
    assert process_watch.stop(impostor) is False
    assert psutil.Process(identity.pid).is_running()


def test_the_old_process_manager_tree_kill_tolerates_a_vanished_process():
    # The latent UnboundLocalError in ProcessManager._kill_tree (psutil.Process failing first).
    import subprocess

    from core.process_manager import process_manager

    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait(timeout=30)
    process_manager._kill_tree(proc)   # must not raise
