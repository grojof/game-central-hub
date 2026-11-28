"""Short-lived launcher that starts a game outside the panel's process tree (design D6).

Run as ``python -m core.launcher`` with a JSON spec on stdin::

    {"command": [...], "cwd": "...", "console_log": "..."}

It starts the game with its console redirected to ``console_log`` (appended) and stdin from NUL,
prints ``{"pid": ..., "create_time": ..., "exe": ...}`` (or ``{"error": ...}``) and exits at once.
The game's parent is then a process that no longer exists, so stopping the panel's service (which
kills the service process and its descendants) does not stop the game.
"""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
from ctypes import wintypes

import psutil

ERROR_ACCESS_DENIED = 5
PROCESS_DUP_HANDLE = 0x0040
SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _duplicate_to(parent_pid: int, process_handle: int) -> int | None:
    """Give the parent (the panel) its own handle to the game, valid from the game's creation.

    A game that exits within a second is gone before the panel could open it; a handle that
    already exists keeps its exit code readable. Rights: wait and read the exit code only.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.DuplicateHandle.restype = wintypes.BOOL
    kernel32.DuplicateHandle.argtypes = (wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                         ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL,
                                         wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    target = kernel32.OpenProcess(PROCESS_DUP_HANDLE, False, parent_pid)
    if not target:
        return None
    try:
        duplicate = wintypes.HANDLE()
        if not kernel32.DuplicateHandle(kernel32.GetCurrentProcess(), wintypes.HANDLE(process_handle), target,
                                        ctypes.byref(duplicate), SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION,
                                        False, 0):
            return None
        return int(duplicate.value)
    finally:
        kernel32.CloseHandle(target)

def _flags(breakaway: bool) -> int:
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if breakaway:
        flags |= getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
    return flags


def launch(spec: dict) -> dict:
    command = [str(part) for part in spec["command"]]
    with open(spec["console_log"], "ab") as console:
        try:
            proc = subprocess.Popen(command, cwd=spec["cwd"], stdin=subprocess.DEVNULL, stdout=console,
                                    stderr=subprocess.STDOUT, creationflags=_flags(breakaway=True))
        except OSError as exc:
            if getattr(exc, "winerror", None) == ERROR_ACCESS_DENIED:
                return {"error": (f"{command[0]}: Windows did not allow the game to be started outside the "
                                  f"panel's job ({exc.strerror or exc}); it would stop with the panel")}
            return {"error": f"{command[0]}: {exc.strerror or exc}"}
    handle = _duplicate_to(int(spec["parent_pid"]), int(proc._handle)) if spec.get("parent_pid") else None
    try:
        game = psutil.Process(proc.pid)
        identity = {"pid": proc.pid, "create_time": game.create_time(), "exe": game.exe(), "handle": handle}
    except psutil.Error:
        # It already exited: report the identity Windows still has through the handle.
        identity = {"pid": proc.pid, "create_time": None, "exe": command[0], "handle": handle}
    proc.returncode = 0  # not ours to wait for: the game outlives this launcher
    return identity


def main() -> int:
    result = launch(json.loads(sys.stdin.read()))
    sys.stdout.write(json.dumps(result))
    sys.stdout.flush()
    return 1 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main())
