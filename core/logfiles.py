"""Persistent, timestamped logs for jobs and game runs, with retention (design D8, D11).

Layout under the panel's data folder (``paths.data``):
``jobs/<job id>.log`` and ``runs/<server id>/<YYYYmmdd-HHMMSS>.log``. Each line starts with a local
ISO-8601 timestamp; lines are flushed one by one so nothing is lost if the panel stops.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

RETENTION_DAYS = 30


def job_log_path(data_dir: str | Path, job_id: int) -> Path:
    return Path(data_dir) / "jobs" / f"{job_id}.log"


def run_log_path(data_dir: str | Path, server_id: int, started: datetime) -> Path:
    return Path(data_dir) / "runs" / str(server_id) / f"{started:%Y%m%d-%H%M%S}.log"


def timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class LogWriter:
    """Append timestamped lines to a log file; safe to use from several threads."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.path, "a", encoding="utf-8", newline="\n")
        self._lock = threading.Lock()

    def write(self, line: str, source: str | None = None) -> None:
        """Write one entry; text with line breaks becomes several lines, each with its timestamp."""
        prefix = f"{timestamp()} " + (f"[{source}] " if source else "")
        parts = line.splitlines() or [""]
        with self._lock:
            if self._file.closed:
                return
            self._file.write("".join(prefix + part + "\n" for part in parts))
            self._file.flush()

    def close(self) -> None:
        with self._lock:
            if not self._file.closed:
                self._file.close()

    def __enter__(self) -> "LogWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def cleanup(data_dir: str | Path, days: int = RETENTION_DAYS) -> list[Path]:
    """Delete job and run logs (``*.log``) not modified for ``days`` days; returns what was removed."""
    limit = time.time() - days * 86400
    removed: list[Path] = []
    for folder in (Path(data_dir) / "jobs", Path(data_dir) / "runs"):
        if not folder.is_dir():
            continue
        for path in folder.rglob("*.log"):
            try:
                if path.stat().st_mtime < limit:
                    path.unlink()
                    removed.append(path)
            except OSError:
                continue  # in use or already gone: try again on the next start
    return removed


def remove_launch_requests(data_dir: str | Path) -> list[Path]:
    """Delete WMI launch requests (``runs/<id>/launch-*.json``) left by a panel that died while
    launching a game: they may hold the game's secrets (change bellwright-driver D2). Called when
    the panel starts, before any launch, so none of them is in use."""
    removed: list[Path] = []
    folder = Path(data_dir) / "runs"
    if not folder.is_dir():
        return removed
    for path in folder.rglob("launch-*.json"):
        try:
            path.unlink()
            removed.append(path)
        except OSError:
            pass
    return removed
