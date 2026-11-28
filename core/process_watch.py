"""Watching and stopping game processes that are not the panel's children (design D7).

Games are launched detached (core.launcher), so their exit code cannot come from ``Popen``. It is
read with the Windows API instead: a handle opened with ``SYNCHRONIZE |
PROCESS_QUERY_LIMITED_INFORMATION`` can wait for any process and read its exit code, even after a
panel restart. A process is "ours" only if pid, creation time and executable all match what was
recorded at launch, so a pid reused by another program after a reboot is never adopted or killed.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

import psutil

from core.processes import kill_tree

SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0x0
WAIT_TIMEOUT = 0x102
INFINITE = 0xFFFFFFFF
CREATE_TIME_TOLERANCE_S = 0.01

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_kernel32.GetExitCodeProcess.restype = wintypes.BOOL
_kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


@dataclass(frozen=True)
class Identity:
    pid: int
    create_time: float
    exe: str


def _same_exe(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def matches(identity: Identity) -> bool:
    """Whether the process with this pid is the one recorded (same creation time and executable)."""
    try:
        proc = psutil.Process(identity.pid)
        return (abs(proc.create_time() - identity.create_time) < CREATE_TIME_TOLERANCE_S
                and _same_exe(proc.exe(), identity.exe))
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return False


class ProcessHandle:
    """An open handle to a process: wait for it and read its exit code."""

    def __init__(self, handle: int, pid: int):
        self._handle, self.pid = handle, pid

    def wait(self, timeout: float | None = None) -> bool:
        """True once the process has ended; False if ``timeout`` (seconds) passed first."""
        millis = INFINITE if timeout is None else max(0, int(timeout * 1000))
        return _kernel32.WaitForSingleObject(self._handle, millis) == WAIT_OBJECT_0

    def exit_code(self) -> int | None:
        """The exit code once the process has ended (unsigned 32-bit), else None."""
        if not self.wait(0):
            return None
        code = wintypes.DWORD()
        if not _kernel32.GetExitCodeProcess(self._handle, ctypes.byref(code)):
            return None
        return int(code.value)

    def close(self) -> None:
        if self._handle:
            _kernel32.CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> "ProcessHandle":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def open_verified(identity: Identity) -> ProcessHandle | None:
    """A handle to the recorded process, or None if it is gone or the pid now belongs to another.

    The handle is opened before the identity check, so the pid cannot be reused in between.
    """
    raw = _kernel32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, identity.pid)
    if not raw:
        return None
    handle = ProcessHandle(raw, identity.pid)
    if handle.wait(0) or not matches(identity):
        handle.close()
        return None
    return handle


def stop(identity: Identity, timeout: float = 10.0) -> bool:
    """Kill the recorded process and its descendants; False (nothing done) if it is not ours."""
    handle = open_verified(identity)
    if handle is None:
        return False
    with handle:
        kill_tree(identity.pid, timeout=timeout)
        handle.wait(timeout)
    return True
