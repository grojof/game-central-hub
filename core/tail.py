"""Reading the end of a log and following what is appended, without reading whole files (spec
server-console "The console reads only what it needs", "The console copes with any output"; design
D6). Used by the console, Load log and the run watcher of core/game_runs.py.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BLOCK = 64 * 1024          # one read
MAX_LINE = 8 * 1024        # longer lines are cut
CUT_MARK = " […]"
LAST_LINES_LIMIT = 256 * 1024


def _open(path):
    """The only place this module opens files (tests count what goes through it)."""
    return open(path, "rb")


def level(line: str) -> str:
    """``error``, ``warn`` or ``info``, from the markers games and Unreal Engine print."""
    lower = line.lower()
    if ": error:" in lower or "logoutputdevice: error" in lower or "fatal error" in lower:
        return "error"
    if ": warning:" in lower or "logoutputdevice: warning" in lower:
        return "warn"
    return "info"


def _text(raw: bytes) -> str:
    line = raw[:-1] if raw.endswith(b"\r") else raw
    if len(line) > MAX_LINE:
        return line[:MAX_LINE].decode("utf-8", errors="replace") + CUT_MARK
    return line.decode("utf-8", errors="replace")


@dataclass
class LastLines:
    lines: list[str]
    earlier_not_loaded: bool     # the byte limit stopped the reading before ``n`` lines


def last_lines(path, n: int, max_bytes: int = LAST_LINES_LIMIT) -> LastLines | None:
    """The last ``n`` lines of a file, read backwards from its end in blocks and never more than
    ``max_bytes``; None when the file does not exist."""
    try:
        handle = _open(path)
    except FileNotFoundError:
        return None
    with handle:
        handle.seek(0, os.SEEK_END)
        position = handle.tell()
        data, read = b"", 0
        while position > 0 and read < max_bytes and data.count(b"\n") <= n:
            step = min(BLOCK, position, max_bytes - read)
            position -= step
            handle.seek(position)
            data = handle.read(step) + data
            read += step
    pieces = data.split(b"\n")
    if pieces and pieces[-1] == b"":
        pieces.pop()                          # the file ends with a newline
    if position > 0 and len(pieces) > 1:
        pieces.pop(0)                         # the first piece started before what was read
    lines = [_text(piece) for piece in pieces[-n:]] if n > 0 else []
    return LastLines(lines, earlier_not_loaded=position > 0 and len(pieces) < n)


SKIP_OVER = 1024 * 1024    # more pending than this: skip ahead to the latest output


def _identity(stat) -> tuple:
    """Changes when the file is replaced by another one (Windows gives the NTFS file index)."""
    if stat.st_ino:
        return (stat.st_dev, stat.st_ino)
    return (stat.st_dev, getattr(stat, "st_birthtime_ns", stat.st_ctime_ns))


@dataclass
class Chunk:
    lines: list[str] = field(default_factory=list)
    skipped: int = 0             # bytes not read because too much was pending


class Follower:
    """The complete lines appended to a file since the last read.

    ``start="end"`` follows only what comes after now (a file created later is read from its
    start); ``"start"`` reads the file from its first byte. Each read is at most ``max_read`` bytes
    (None: everything pending) and, when more than ``skip_over`` bytes are pending, jumps to the
    latest ``max_read`` bytes and reports the bytes skipped (None: never skip). A replaced or
    emptied file is followed from its start; a line longer than MAX_LINE is cut.
    """

    def __init__(self, path, start: str = "end", max_read: int | None = BLOCK,
                 skip_over: int | None = SKIP_OVER):
        self.path = Path(path)
        self.max_read, self.skip_over = max_read, skip_over
        self.pending = b""
        self.skipping = False    # after a jump: drop bytes up to the next newline
        stat = self._stat()
        self.identity = _identity(stat) if stat else None
        self.offset = stat.st_size if stat and start == "end" else 0

    def _stat(self):
        try:
            return os.stat(self.path)
        except OSError:
            return None

    @property
    def exists(self) -> bool:
        return self.path.exists()

    def read(self, final: bool = False) -> Chunk:
        stat = self._stat()
        if stat is None:
            return Chunk()
        identity = _identity(stat)
        if identity != self.identity or stat.st_size < self.offset:
            self.identity, self.offset, self.pending, self.skipping = identity, 0, b"", False
        chunk = Chunk()
        pending = stat.st_size - self.offset
        if pending > 0:
            if self.skip_over is not None and pending > self.skip_over:
                jump_to = stat.st_size - (self.max_read or BLOCK)
                chunk.skipped = jump_to - self.offset
                self.offset, self.pending, self.skipping = jump_to, b"", True
                pending = stat.st_size - self.offset
            size = pending if self.max_read is None else min(self.max_read, pending)
            try:
                with _open(self.path) as handle:
                    handle.seek(self.offset)
                    data = handle.read(size)
            except OSError:
                data = b""
            self.offset += len(data)
            chunk.lines = self._lines(data)
        if final and self.pending and not self.skipping:
            chunk.lines.append(_text(self.pending))
            self.pending = b""
        return chunk

    def _lines(self, data: bytes) -> list[str]:
        lines = []
        while data:
            newline = data.find(b"\n")
            if self.skipping:
                if newline < 0:
                    break
                data, self.skipping = data[newline + 1:], False
                continue
            if newline < 0:
                self.pending = (self.pending + data)[:MAX_LINE + 1]   # bounded while the line goes on
                break
            lines.append(_text((self.pending + data[:newline])[:MAX_LINE + 1]))
            self.pending, data = b"", data[newline + 1:]
        return lines
