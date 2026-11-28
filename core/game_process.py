"""Starting game processes detached from the panel (design D6).

The panel runs ``core.launcher`` with its own interpreter; the launcher starts the game and exits,
so the game is not a descendant of the panel. Only the identity (pid, creation time, executable)
comes back; the game's console goes to a file that the panel follows.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
LAUNCH_TIMEOUT_S = 30


class LaunchError(Exception):
    """The game could not be started; the message says why."""


@dataclass(frozen=True)
class LaunchInfo:
    pid: int
    create_time: float | None   # None if the game had already exited when the launcher looked
    exe: str
    handle: int | None = None   # a handle valid in this process, from the game's creation


def launch(command: list[str], cwd: str | Path, console_log: str | Path) -> LaunchInfo:
    console_log = Path(console_log)
    console_log.parent.mkdir(parents=True, exist_ok=True)
    spec = {"command": [str(c) for c in command], "cwd": str(cwd), "console_log": str(console_log),
            "parent_pid": os.getpid()}
    try:
        done = subprocess.run([sys.executable, "-m", "core.launcher"], cwd=APP_DIR, input=json.dumps(spec),
                              capture_output=True, text=True, timeout=LAUNCH_TIMEOUT_S,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(f"the launcher could not run ({exc})") from exc
    try:
        result = json.loads(done.stdout)
    except ValueError:
        raise LaunchError(f"the launcher failed: {(done.stderr or done.stdout).strip()[-500:]}") from None
    if "error" in result:
        raise LaunchError(result["error"])
    created = result.get("create_time")
    return LaunchInfo(int(result["pid"]), None if created is None else float(created), str(result["exe"]),
                      result.get("handle"))
