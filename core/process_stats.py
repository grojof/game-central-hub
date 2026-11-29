"""CPU and memory of a running game (design D5).

Figures come only from the process whose pid, creation time and executable match the stored
runtime row (``process_watch.matches``), plus its child processes. psutil measures CPU between two
calls on the same ``Process`` object, so the objects are kept between polls; the first poll of a
game reports 0 % CPU and later ones the real value. Entries of processes that ended are dropped.
"""

from __future__ import annotations

import threading

import psutil

from core.process_watch import Identity, matches

ACTIVE = ("starting", "running", "stopping")

# (pid, create_time) of the game -> {pid: psutil.Process} of the game and its children
_cache: dict[tuple[int, float], dict[int, psutil.Process]] = {}
_lock = threading.Lock()
_CPUS = psutil.cpu_count() or 1


def figures(row: dict) -> dict | None:
    """``{"cpu_percent": 0-100, "memory_bytes": int}`` for a running, verified game, else None."""
    if row.get("state") not in ACTIVE or not row.get("pid") or not row.get("pid_create_time"):
        return None
    identity = Identity(int(row["pid"]), float(row["pid_create_time"]), str(row.get("exe") or ""))
    key = (identity.pid, identity.create_time)
    if not matches(identity):
        with _lock:
            _cache.pop(key, None)
        return None
    with _lock:
        known = _cache.setdefault(key, {})
        try:
            root = known.get(identity.pid) or psutil.Process(identity.pid)
            known[identity.pid] = root
            live = {identity.pid: root}
            for child in root.children(recursive=True):
                live[child.pid] = known.get(child.pid) or child
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            _cache.pop(key, None)
            return None
        cpu = 0.0
        memory = 0
        for pid, proc in list(live.items()):
            try:
                cpu += proc.cpu_percent(interval=None)
                memory += proc.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                live.pop(pid, None)
        _cache[key] = live
    return {"cpu_percent": min(100.0, cpu / _CPUS), "memory_bytes": memory}


def cached() -> int:
    with _lock:
        _prune()
        return len(_cache)


def _prune() -> None:
    for key in [k for k in _cache if not psutil.pid_exists(k[0])]:
        _cache.pop(key, None)


def reset() -> None:
    with _lock:
        _cache.clear()
