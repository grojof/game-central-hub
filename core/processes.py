"""Process helpers shared by the install jobs and the game process manager."""

from __future__ import annotations

import psutil


def kill_tree(pid: int, timeout: float = 10.0) -> None:
    """Terminate a process and every process it started, then kill whatever is left.

    A process that is already gone is not an error (the parent may have exited first).
    """
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    try:
        procs = parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        procs = [parent]
    for proc in procs:
        try:
            proc.terminate()
        except psutil.NoSuchProcess:
            pass
    _gone, alive = psutil.wait_procs(procs, timeout=timeout)
    for proc in alive:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(alive, timeout=timeout)
