"""Ask a game to close the way Ctrl+Break in its console would (change unattended-servers D1).

Games are launched in their own process group with a console of their own and no window
(core.launcher), so a Ctrl+Break sent to that group reaches the game and its children and lets
it save and exit. The panel runs as a service with no console, and attaching its own process to a
game's console would expose it to that console's events, so a short-lived helper does it: the
panel's own Python in isolated mode with a fixed script and the game's pid as an integer.

Only game_runs calls this, and only for a pid it launched and verified. ``RUNNER`` is what tests
replace.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from typing import Callable

logger = logging.getLogger(__name__)
_TIMEOUT_S = 10

# FreeConsole: the helper may have been given one; AttachConsole: join the game's console;
# SetConsoleCtrlHandler(None, True): ignore the event in the helper itself; CTRL_BREAK_EVENT (1)
# to the process group whose id is the game's pid.
_HELPER = """
import ctypes, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
pid = int(sys.argv[1])
k.FreeConsole()
if not k.AttachConsole(pid):
    sys.exit(10)
k.SetConsoleCtrlHandler(None, True)
ok = k.GenerateConsoleCtrlEvent(1, pid)
k.FreeConsole()
sys.exit(0 if ok else 11)
"""


def _run(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(args, **kwargs)


RUNNER: Callable[..., subprocess.CompletedProcess] = _run


def send_break(pid: int) -> bool:
    """Send Ctrl+Break to the console process group of ``pid``; True if it was delivered."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    flags = getattr(subprocess, "DETACHED_PROCESS", 0x8) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = RUNNER([sys.executable, "-I", "-c", _HELPER, str(pid)], stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                        timeout=_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("The close request to process %s could not be sent: %s", pid, exc)
        return False
    if result.returncode != 0:
        logger.warning("The close request to process %s failed (helper exit code %s)", pid, result.returncode)
        return False
    return True
