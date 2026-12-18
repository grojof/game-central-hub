"""Short-lived launcher that starts a game outside the panel's process tree (design D6).

Two ways to run it:

- ``python -m core.launcher`` with a JSON spec on stdin, result as JSON on stdout (the normal path,
  started by the panel);
- ``python -m core.launcher --spec <file> --result <file>`` (the fallback path, started through
  WMI when the panel's job forbids breakaway; see core.game_process).

Spec: ``{"command": [...], "cwd": "...", "console_log": "...", "parent_pid": N, "outside_job": bool}``.
It starts the game with its console appended to ``console_log`` and stdin from NUL, duplicates the
game's process handle into the panel (``parent_pid``) so a game that exits at once keeps its exit
code, reports ``{"pid", "create_time", "exe", "handle"}`` or ``{"error", "code"}``, and exits. The
game's parent is then a process that no longer exists, so stopping the panel's service (which kills
the service process and its descendants) does not stop the game.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

import psutil

ERROR_ACCESS_DENIED = 5
PROCESS_DUP_HANDLE = 0x0040
SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _duplicate_to(parent_pid: int, process_handle: int) -> int | None:
    """Give the panel its own handle to the game, valid from the game's creation.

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
    # Variables a driver gives its game are added to this process's environment (change
    # bellwright-driver D2); without them the game inherits it unchanged.
    env = {**os.environ, **spec["env"]} if spec.get("env") else None
    with open(spec["console_log"], "ab") as console:
        breakaway = True
        while True:
            try:
                proc = subprocess.Popen(command, cwd=spec["cwd"], stdin=subprocess.DEVNULL, stdout=console,
                                        stderr=subprocess.STDOUT, creationflags=_flags(breakaway), env=env)
                break
            except OSError as exc:
                if getattr(exc, "winerror", None) == ERROR_ACCESS_DENIED and breakaway:
                    if spec.get("outside_job"):
                        breakaway = False   # already started outside the panel's job (WMI): no need
                        continue
                    return {"code": "breakaway_denied",
                            "error": (f"{command[0]}: Windows did not allow the game to be started outside "
                                      f"the panel's job ({exc.strerror or exc})")}
                return {"code": "launch_failed", "error": f"{command[0]}: {exc.strerror or exc}"}
    handle = _duplicate_to(int(spec["parent_pid"]), int(proc._handle)) if spec.get("parent_pid") else None
    try:
        game = psutil.Process(proc.pid)
        identity = {"pid": proc.pid, "create_time": game.create_time(), "exe": game.exe(), "handle": handle}
    except psutil.Error:
        # It already exited: the duplicated handle still holds its exit code.
        identity = {"pid": proc.pid, "create_time": None, "exe": command[0], "handle": handle}
    proc.returncode = 0  # not ours to wait for: the game outlives this launcher
    return identity


def main(argv: list[str]) -> int:
    if "--spec" in argv:
        spec_path = Path(argv[argv.index("--spec") + 1])
        result_path = Path(argv[argv.index("--result") + 1])
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        try:
            spec_path.unlink()   # it may hold the game's secrets (environment): gone before the game starts
        except OSError:
            pass
        result = launch(spec)
        partial = result_path.with_name(result_path.name + ".tmp")
        partial.write_text(json.dumps(result), encoding="utf-8")
        os.replace(partial, result_path)   # the panel only ever reads a complete result
    else:
        result = launch(json.loads(sys.stdin.read()))
        sys.stdout.write(json.dumps(result))
        sys.stdout.flush()
    return 1 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
