"""Which output files of a server the console may read or send, and where they may be (spec
server-console "Two sources of output", "Downloads send only the panel's own logs"; design D7, D8).

The service runs as LocalSystem: every file is resolved (symlinks included) and must lie inside
its allowed folder, or it is treated as absent.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path

GAME, CONSOLE = "game", "console"
LINES_DEFAULT, LINES_MIN, LINES_MAX = 500, 50, 2000


class UnknownSource(ValueError):
    """A source the server does not have."""


def inside(path, root) -> Path | None:
    """``path`` resolved, if it lies inside ``root`` (both resolved); otherwise None."""
    if not path:
        return None
    try:
        resolved, base = Path(path).resolve(), Path(root).resolve()
    except OSError:
        return None
    return resolved if resolved.is_relative_to(base) else None


def _game_log(driver, install_path: str) -> str | None:
    try:
        return driver.get_log_path(install_path) if driver is not None else None
    except Exception:          # a driver that cannot work out its log has none
        return None


def sources(driver, install_path: str) -> list[str]:
    """The sources a server has: its game log first when the driver declares one."""
    return [GAME, CONSOLE] if _game_log(driver, install_path) else [CONSOLE]


def choose(requested: str | None, driver, install_path: str) -> str:
    available = sources(driver, install_path)
    if requested in (None, ""):
        return available[0]
    if requested not in available:
        raise UnknownSource(requested)
    return requested


def path_of(source: str, inst: dict, driver, row: dict, data_dir) -> Path | None:
    """The file of ``source`` for this server, inside its allowed folder; None when there is none."""
    if source == GAME:
        return inside(_game_log(driver, inst["install_path"]), inst["install_path"])
    if source == CONSOLE:
        return inside(row.get("console_log"), Path(data_dir) / "runs" / str(inst["id"]))
    raise UnknownSource(source)


def lines_wanted(raw) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return LINES_DEFAULT
    return max(LINES_MIN, min(LINES_MAX, value))


def slug(name: str, server_id: int) -> str:
    """The server's name for a file name: ASCII letters, digits and hyphens (``server-<id>`` if
    nothing is left)."""
    ascii_name = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or f"server-{server_id}"


def download_name(inst: dict, label: str, path: Path) -> str:
    """``<server>-<label>-<YYYYMMDD-HHMM>.log``, dated by the file's last change."""
    stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y%m%d-%H%M")
    return f"{slug(inst['name'], inst['id'])}-{label}-{stamp}.log"
