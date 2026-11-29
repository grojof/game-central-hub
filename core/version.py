"""The panel's own version (change panel-updates D1).

A published package carries ``VERSION`` (``X.Y.Z``, written by setup/build-release.ps1). An
installation made any other way (deploy.bat from a git checkout) is a development build, shown
with the stamp deploy.bat leaves in ``DEPLOYED_VERSION.txt`` when there is one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
_NUMBER = re.compile(r"(\d+)\.(\d+)\.(\d+)")


@dataclass(frozen=True)
class Version:
    number: str | None          # "1.2.0" for a release, None for a development build
    release: bool
    stamp: str | None = None    # deploy.bat's stamp of a development build


def parse(text: str | None) -> tuple[int, int, int] | None:
    """``X.Y.Z`` as numbers; None for anything else (no "v", no suffix)."""
    match = _NUMBER.fullmatch(text.strip()) if isinstance(text, str) else None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else None


def _read(path: Path, limit: int = 200) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit].strip() or None
    except OSError:
        return None


def installed(app_dir: Path = APP_DIR) -> Version:
    number = _read(app_dir / "VERSION")
    if parse(number) is not None:
        return Version(number=number, release=True)
    return Version(number=None, release=False, stamp=_read(app_dir / "DEPLOYED_VERSION.txt"))


def is_newer(candidate: str, current: Version) -> bool:
    """Whether release ``candidate`` is newer than ``current``; any release is newer than a
    development build, so a git deploy is offered the latest release."""
    new = parse(candidate)
    if new is None:
        return False
    old = parse(current.number) if current.release else None
    return old is None or new > old
