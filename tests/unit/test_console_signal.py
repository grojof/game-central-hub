"""The close request sent to a game's console (change unattended-servers D1, task 1.2)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from core import console_signal


class Recorder:
    def __init__(self, returncode: int = 0, error: Exception | None = None):
        self.returncode, self.error, self.calls = returncode, error, []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(args, self.returncode)


@pytest.fixture
def recorder(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(console_signal, "RUNNER", rec)
    return rec


def test_the_helper_is_the_panels_python_isolated_and_without_a_console(recorder):
    assert console_signal.send_break(4321) is True
    (args, kwargs), = recorder.calls
    assert args[0] == sys.executable
    assert args[1] == "-I" and args[2] == "-c"
    assert args[-1] == "4321"
    flags = kwargs["creationflags"]
    assert flags & getattr(subprocess, "DETACHED_PROCESS", 0x8) == getattr(subprocess, "DETACHED_PROCESS", 0x8)
    assert kwargs["timeout"] > 0


def test_the_helper_script_sends_ctrl_break_to_the_group_of_the_game(recorder):
    console_signal.send_break(77)
    script = recorder.calls[0][0][3]
    assert "AttachConsole" in script and "GenerateConsoleCtrlEvent" in script
    assert "SetConsoleCtrlHandler" in script   # the helper itself ignores the signal


@pytest.mark.parametrize("pid", ["12; rm -rf", 0, -5, True, 3.5])
def test_only_a_positive_integer_pid_is_accepted(recorder, pid):
    assert console_signal.send_break(pid) is False
    assert recorder.calls == []


def test_a_helper_that_fails_gives_false(monkeypatch):
    monkeypatch.setattr(console_signal, "RUNNER", Recorder(returncode=11))
    assert console_signal.send_break(4321) is False


def test_a_helper_that_cannot_run_or_hangs_gives_false(monkeypatch):
    monkeypatch.setattr(console_signal, "RUNNER", Recorder(error=subprocess.TimeoutExpired("python", 10)))
    assert console_signal.send_break(4321) is False
    monkeypatch.setattr(console_signal, "RUNNER", Recorder(error=OSError("no python")))
    assert console_signal.send_break(4321) is False
