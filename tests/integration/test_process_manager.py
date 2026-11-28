"""Integration tests: core.process_manager with real child processes (design D3, D4)."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

import psutil
import pytest

from tests.helpers import wait_until

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_SERVER = REPO_ROOT / "tools" / "mock_server.py"


def _pm():
    from core.process_manager import process_manager
    return process_manager


def test_generic_driver_runs_the_mock_server_and_stop_kills_it(tmp_path):
    from drivers.generic import DRIVER

    pm = _pm()
    cmd = DRIVER.get_start_command(str(tmp_path), {
        "executable": sys.executable,
        "arguments": f"{MOCK_SERVER} --name IntegrationTest",
    })
    assert asyncio.run(pm.start(1, cmd, str(tmp_path), capture_stdout=True)) is True
    assert pm.is_running(1)

    wait_until(lambda: any("IntegrationTest starting" in line for line in pm.get_log_buffer(1)),
               timeout=15, message="the mock server banner")
    stats = pm.get_stats(1)
    assert stats["running"] is True and stats["pid"] > 0
    pid = stats["pid"]

    assert asyncio.run(pm.stop(1)) is True
    assert not pm.is_running(1)
    wait_until(lambda: not psutil.pid_exists(pid), timeout=10, message="the process to exit")


def test_a_second_start_of_a_running_instance_is_refused(tmp_path):
    pm = _pm()
    cmd = [sys.executable, "-c", "import time; time.sleep(60)"]
    assert asyncio.run(pm.start(2, cmd, str(tmp_path))) is True
    assert asyncio.run(pm.start(2, cmd, str(tmp_path))) is False
    asyncio.run(pm.stop(2))


def test_stop_kills_the_whole_process_tree(tmp_path):
    pm = _pm()
    child_pid_file = tmp_path / "child.pid"
    parent_code = (
        "import subprocess, sys, time, pathlib;"
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        f"pathlib.Path(r'{child_pid_file}').write_text(str(c.pid));"
        "time.sleep(60)"
    )
    assert asyncio.run(pm.start(3, [sys.executable, "-c", parent_code], str(tmp_path))) is True
    wait_until(lambda: child_pid_file.exists() and child_pid_file.read_text(), timeout=15, message="the child pid")
    child_pid = int(child_pid_file.read_text())
    assert psutil.pid_exists(child_pid)

    asyncio.run(pm.stop(3))
    wait_until(lambda: not psutil.pid_exists(child_pid), timeout=15, message="the child to be killed")


def test_a_process_that_exits_on_its_own_is_no_longer_tracked(tmp_path):
    pm = _pm()
    assert asyncio.run(pm.start(4, [sys.executable, "-c", "print('bye')"], str(tmp_path))) is True
    wait_until(lambda: not pm.is_running(4), timeout=15, message="the process to finish")
    assert pm.get_stats(4) == {"running": False}


@pytest.mark.windows
@pytest.mark.skipif(sys.platform != "win32", reason="NTSTATUS exit codes are Windows-specific")
def test_a_missing_dll_exit_code_is_explained_in_the_panel_log(tmp_path, caplog):
    # Current behaviour: the reason is logged by the panel (the per-instance buffer is discarded
    # when the process ends; the redesign keeps it — see analysis §2.1).
    pm = _pm()
    with caplog.at_level(logging.WARNING, logger="core.process_manager"):
        assert asyncio.run(pm.start(5, [sys.executable, "-c", "import sys; sys.exit(3221225781)"], str(tmp_path)))
        wait_until(lambda: not pm.is_running(5), timeout=15, message="the process to exit")
        wait_until(lambda: any("0xC0000135" in r.getMessage() for r in caplog.records), timeout=5,
                   message="the exit reason in the log")
