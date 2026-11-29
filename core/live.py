"""Bounds on the live connections open at once (spec live-updates "Live connections cannot hold the
service"; design D4). Every stream holds a slot for as long as it is open; a stream that ends in
any way (finished, client gone, cancelled at shutdown) releases it in its ``with`` block.
"""

from __future__ import annotations

import threading
from collections import Counter

PER_SESSION = 4
TOTAL = 32


class Slot:
    def __init__(self, registry: "LiveRegistry", key: str):
        self._registry, self._key, self._held = registry, key, True

    def release(self) -> None:
        if self._held:
            self._held = False
            self._registry._release(self._key)

    def __enter__(self) -> "Slot":
        return self

    def __exit__(self, *exc) -> bool:
        self.release()
        return False


class LiveRegistry:
    def __init__(self, per_session: int = PER_SESSION, total: int = TOTAL):
        self.per_session, self.total = per_session, total
        self._open: Counter[str] = Counter()
        self._lock = threading.Lock()

    def acquire(self, key: str) -> Slot | None:
        """A slot for session ``key``, or None when its limit or the total is reached."""
        with self._lock:
            if self._open[key] >= self.per_session or sum(self._open.values()) >= self.total:
                return None
            self._open[key] += 1
        return Slot(self, key)

    def _release(self, key: str) -> None:
        with self._lock:
            self._open[key] -= 1
            if self._open[key] <= 0:
                del self._open[key]

    def open_count(self, key: str | None = None) -> int:
        with self._lock:
            return self._open[key] if key is not None else sum(self._open.values())


registry = LiveRegistry()
