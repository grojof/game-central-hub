"""Live checks of what games need from Windows (spec panel-ui "The System page shows the game
prerequisites"; design D7).

``prerequisites.json`` (next to the application, shared with the installer) lists each game
prerequisite and how to check it: files in the Windows ``System32`` folder, or the installed
Visual C++ runtime version from the registry. Checks only look at the disk and the registry, so they
run on every page view and see a fix made by hand without reinstalling.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

APP_DIR = Path(__file__).resolve().parent.parent
MANIFEST_NAME = "prerequisites.json"

# Injection points for tests: the folder with the system DLLs and the Visual C++ version reader.
SYSTEM_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32"

_VC_KEYS = (r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64",
            r"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64")

PRESENT, MISSING, OUTDATED = "present", "missing", "outdated"


@dataclass(frozen=True)
class Result:
    id: str
    state: str                              # present | missing | outdated
    missing_files: tuple[str, ...] = ()
    installed: str | None = None            # Visual C++ only
    required: str | None = None             # Visual C++ only


def read_vc_runtime_version() -> str | None:
    """The installed Visual C++ 2015-2022 x64 runtime version, or None."""
    try:
        import winreg
    except ImportError:                     # not Windows
        return None
    best: tuple[int, ...] | None = None
    for key_path in _VC_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                if winreg.QueryValueEx(key, "Installed")[0] != 1:
                    continue
                version = tuple(int(winreg.QueryValueEx(key, name)[0]) for name in ("Major", "Minor", "Bld", "Rbld"))
        except OSError:
            continue
        if best is None or version > best:
            best = version
    return ".".join(map(str, best)) if best else None


vc_reader: Callable[[], str | None] = read_vc_runtime_version


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def load_manifest(app_dir: Path = APP_DIR) -> dict:
    return json.loads((Path(app_dir) / MANIFEST_NAME).read_text(encoding="utf-8"))


def _check(entry: dict) -> Result:
    check = entry["check"]
    if "vc_runtime_min" in check:
        required = check["vc_runtime_min"]
        installed = vc_reader()
        if installed is None:
            state = MISSING
        else:
            state = PRESENT if _version(installed) >= _version(required) else OUTDATED
        return Result(entry["id"], state, installed=installed, required=required)
    missing = tuple(name for name in check["system_files"] if not (SYSTEM_DIR / name).exists())
    return Result(entry["id"], MISSING if missing else PRESENT, missing_files=missing)


def check_all(manifest: dict | None = None) -> list[Result]:
    """Every game prerequisite of the manifest, in manifest order."""
    manifest = load_manifest() if manifest is None else manifest
    return [_check(entry) for entry in manifest["game_prerequisites"]]


def needed_by(prerequisite_id: str) -> list[str]:
    """Display names of the games (drivers) that declare ``prerequisite_id``, sorted."""
    from core import driver_loader

    if not driver_loader.list_drivers():
        driver_loader.load_drivers()
    return sorted(d.display_name for d in driver_loader.list_drivers() if prerequisite_id in d.prerequisites)


@dataclass(frozen=True)
class Shown:
    """A result in the reader's language, for the System page and ``manage.py prerequisites``."""
    id: str
    state: str
    name: str
    state_label: str
    games: str              # "" when no game declares it
    detail: str             # missing files or versions; "" when present
    impact: str             # what happens; "" when present
    advice: str             # what to do; "" when present


def describe(result: Result, lang: str) -> Shown:
    from core import i18n

    games = ", ".join(needed_by(result.id))
    detail = impact = advice = ""
    if result.state != PRESENT:
        impact = i18n.t(lang, f"system.prereq.{result.id}.impact")
        advice = i18n.t(lang, f"system.prereq.{result.id}.advice")
        if result.state == OUTDATED:
            detail = i18n.t(lang, "system.prereq.outdated", installed=result.installed, required=result.required)
        elif result.missing_files:
            detail = i18n.t(lang, "system.prereq.missing_files", files=", ".join(result.missing_files))
    return Shown(result.id, result.state, i18n.t(lang, f"system.prereq.{result.id}.name"),
                 i18n.t(lang, f"system.prereq.state.{result.state}"), games, detail, impact, advice)
