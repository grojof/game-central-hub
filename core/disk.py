"""The drives the panel uses and how much room they have (spec disk-space; change
game-updates-and-disk D6).

The games folder, the backups folder and the panel's data folder may share a drive; each drive is
listed once with what the panel keeps on it. A drive is low below 10 GB or 10 % free. ``USAGE`` is
what tests replace.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import psutil

GB = 1024 ** 3
LOW_FREE_BYTES = 10 * GB
LOW_FREE_FRACTION = 0.10
STEAMCMD_MIN_FREE = 2 * GB          # below this, no install or update can succeed

# What the panel keeps on a drive, keyed by its configuration path (the catalog has a text each).
FOLDERS = (("servers_base", "games"), ("backups", "backups"), ("data", "data"))


@dataclass(frozen=True)
class Usage:
    total: int
    free: int


@dataclass(frozen=True)
class Drive:
    drive: str
    uses: tuple[str, ...]
    total: int
    free: int


def _usage(path: Path) -> Usage:
    found = psutil.disk_usage(str(path))
    return Usage(total=found.total, free=found.free)


USAGE: Callable[[Path], Usage] = _usage


def nearest_existing(path: str | Path) -> Path:
    """The folder itself, or its nearest parent that exists (a folder not created yet will be on
    that parent's drive)."""
    folder = Path(path).absolute()
    while not folder.exists() and folder.parent != folder:
        folder = folder.parent
    return folder


def free_bytes(path: str | Path) -> int:
    return USAGE(nearest_existing(path)).free


def drives(cfg: dict) -> list[Drive]:
    """The drives of the games, backups and data folders, each once, in that order of first use; a
    drive that cannot be read is left out."""
    found: dict[str, dict] = {}
    for key, use in FOLDERS:
        value = (cfg.get("paths") or {}).get(key)
        if not value:
            continue
        folder = nearest_existing(value)
        anchor = folder.anchor or str(folder)
        if anchor in found:
            if use not in found[anchor]["uses"]:
                found[anchor]["uses"].append(use)
            continue
        try:
            usage = USAGE(folder)
        except OSError:
            continue
        found[anchor] = {"uses": [use], "usage": usage}
    return [Drive(drive=anchor, uses=tuple(item["uses"]), total=item["usage"].total, free=item["usage"].free)
            for anchor, item in found.items()]


def is_low(drive: Drive) -> bool:
    return drive.free < LOW_FREE_BYTES or (drive.total > 0 and drive.free < drive.total * LOW_FREE_FRACTION)


def low(cfg: dict) -> list[Drive]:
    """The drives the panel uses that are running out of space (spec "Low disk space is announced")."""
    return [drive for drive in drives(cfg) if is_low(drive)]
