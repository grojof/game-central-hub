"""Short-lived launcher that starts a game outside the panel's process tree (design D6).

Run as ``python -m core.launcher`` with a JSON spec on stdin::

    {"command": [...], "cwd": "...", "console_log": "..."}

It starts the game with its console redirected to ``console_log`` (appended) and stdin from NUL,
prints ``{"pid": ..., "create_time": ..., "exe": ...}`` (or ``{"error": ...}``) and exits at once.
The game's parent is then a process that no longer exists, so stopping the panel's service (which
kills the service process and its descendants) does not stop the game.
"""

from __future__ import annotations

import json
import subprocess
import sys

import psutil

ERROR_ACCESS_DENIED = 5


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
    try:
        game = psutil.Process(proc.pid)
        identity = {"pid": proc.pid, "create_time": game.create_time(), "exe": game.exe()}
    except psutil.Error as exc:  # it exited at once
        return {"error": f"{command[0]}: the process ended as soon as it started ({exc})"}
    proc.returncode = 0  # not ours to wait for: the game outlives this launcher
    return identity


def main() -> int:
    result = launch(json.loads(sys.stdin.read()))
    sys.stdout.write(json.dumps(result))
    sys.stdout.flush()
    return 1 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main())
