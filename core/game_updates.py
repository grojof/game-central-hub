"""Whether a Steam game has a newer build than the one installed (spec game-updates; change
game-updates-and-disk D1-D3).

SteamCMD's ``+app_info_print <id>`` prints the app's information as VDF after some status lines;
the build of the public branch is ``depots -> branches -> public -> buildid``. The installed build
is the ``buildid`` of the installation's ``appmanifest_<id>.acf``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import database
from core import jobs, messages, steamcmd_job
from core.logfiles import LogWriter
from core.steamcmd_manager import detect_steamcmd

logger = logging.getLogger(__name__)
LAST_LINES = 8


class CheckFailed(Exception):
    """SteamCMD gave no build for the app; the message has the reason or its last lines."""


def _last_lines(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " / ".join(lines[-LAST_LINES:]) or "no output"


def _app_block(text: str, app_id: int) -> str | None:
    """The VDF block that starts at the line ``"<app_id>"``, up to its closing brace."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == f'"{app_id}"'), None)
    if start is None:
        return None
    depth, seen = 0, False
    for end in range(start + 1, len(lines)):
        depth += lines[end].count("{") - lines[end].count("}")
        seen = seen or "{" in lines[end]
        if seen and depth <= 0:
            return "\n".join(lines[start:end + 1])
    return None


def parse_build(text: str, app_id: int) -> int:
    """The public branch's build in SteamCMD's ``app_info_print`` output; CheckFailed otherwise."""
    block = _app_block(text, app_id)
    if block is None:
        raise CheckFailed(f"SteamCMD printed no information for app {app_id}: {_last_lines(text)}")
    try:
        app = steamcmd_job.parse_keyvalues(block)[str(app_id)]
        build = app["depots"]["branches"]["public"]["buildid"]
    except (ValueError, KeyError, TypeError):
        raise CheckFailed(f"SteamCMD printed no public build for app {app_id}: {_last_lines(text)}") from None
    if not isinstance(build, str) or not build.isdigit():
        raise CheckFailed(f"SteamCMD printed an unexpected build for app {app_id}: {build!r}")
    return int(build)


def is_pending(installed: int | None, latest: int | None) -> bool:
    """Steam build ids only grow: an update is pending when Steam's is later than the installed one
    (a cache lag that reports an older build counts as up to date)."""
    return bool(installed) and bool(latest) and latest > installed


@dataclass(frozen=True)
class _Session:
    """What steamcmd_job's runner needs to run one SteamCMD session."""
    steamcmd: list[str]
    steamcmd_dir: Path
    stall_seconds: float
    sample_interval: float


def check_args(app_id: int) -> list[str]:
    return steamcmd_job.BASE_ARGS + ["+login", "anonymous", "+app_info_update", "1",
                                     "+app_info_print", str(int(app_id)), "+quit"]


def fetch_build(steamcmd: list[str], steamcmd_dir: Path, app_id: int, log_path: Path,
                stall_seconds: float = 120, sample_interval: float = 1.0) -> int:
    """Run SteamCMD once and return the public build of ``app_id`` (D1). Its lines go to
    ``log_path``, replaced each time. A SteamCMD that fails, prints no build, or stops working for
    ``stall_seconds`` raises CheckFailed."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.unlink(missing_ok=True)
    log = LogWriter(log_path)
    try:
        session = _Session(list(steamcmd), Path(steamcmd_dir), stall_seconds, sample_interval)
        try:
            result = steamcmd_job._run_steamcmd(session, check_args(app_id), log)
        except steamcmd_job._Stalled:
            raise CheckFailed(f"SteamCMD stopped working for {stall_seconds:g} s and was stopped") from None
        except OSError as exc:
            raise CheckFailed(f"SteamCMD could not be run: {exc}") from exc
        if result.exit_code != 0:
            raise CheckFailed(f"SteamCMD exited with code {result.exit_code}: {_last_lines(result.stdout)}")
        return parse_build(result.stdout, app_id)
    finally:
        log.close()


# --- The check per server, and its result (D2, D3) --------------------------------------------

CHECK_EVERY = timedelta(hours=24)


def _steamcmd(cfg: dict) -> tuple[list[str], Path] | None:
    """The SteamCMD the panel uses (as the install route finds it), or None."""
    status = detect_steamcmd(cfg, include_version=False)
    path = Path(status["path"]) if status["detected"] else None
    if path is None or not path.is_file():
        return None
    return [str(path)], path.parent


STEAMCMD: Callable[[dict], tuple[list[str], Path] | None] = _steamcmd


def _now() -> datetime:
    return datetime.now().astimezone()


def _app_id(driver: Any) -> int | None:
    app_id = getattr(driver, "steam_app_id", None) if driver is not None else None
    return int(app_id) if app_id else None


def installed_build(inst: dict, driver: Any) -> int | None:
    """The build of a complete installation, from its manifest; None when it is not installed."""
    app_id = _app_id(driver)
    if app_id is None:
        return None
    state = steamcmd_job.read_manifest(steamcmd_job.manifest_path(inst["install_path"], app_id))
    return state.build_id if state is not None and state.fully_installed else None


def check(inst: dict, cfg: dict, driver: Any, now: datetime | None = None) -> None:
    """Ask Steam now for the server's public build and record it (or why it could not)."""
    app_id = _app_id(driver)
    if app_id is None:
        return
    at = (now.astimezone() if now else _now()).isoformat(timespec="seconds")
    steam = STEAMCMD(cfg)
    if steam is None:
        database.update_instance_settings_sync(inst["id"], game_checked_at=at,
                                               game_check_error=messages.dumps(messages.message("steamcmd.not_detected")))
        return
    log = Path(cfg["paths"]["data"]) / "jobs" / f"game-check-{inst['id']}.log"
    try:
        build = fetch_build(steam[0], steam[1], app_id, log)
    except CheckFailed as exc:
        logger.warning("Game update check of server %s failed: %s", inst["id"], exc)
        database.update_instance_settings_sync(inst["id"], game_checked_at=at, game_check_error=messages.dumps(
            messages.message("game.check_failed", reason=str(exc))))
        return
    database.update_instance_settings_sync(inst["id"], game_build_latest=build, game_checked_at=at, game_check_error=None)


def view(inst: dict, driver: Any) -> dict | None:
    """What the server page and the dashboard show; None for a server without a Steam app."""
    if _app_id(driver) is None:
        return None
    installed = installed_build(inst, driver)
    error = messages.loads(inst.get("game_check_error"))
    latest = inst.get("game_build_latest")
    return {"installed": installed, "latest": latest, "checked_at": inst.get("game_checked_at"), "error": error,
            "pending": error is None and is_pending(installed, latest)}


def _last_check(inst: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(inst["game_checked_at"]) if inst.get("game_checked_at") else None
    except ValueError:
        return None


def check_one_due(now: datetime, cfg: dict, driver_for: Callable[[dict], Any]) -> int | None:
    """The daily check: at most one installed Steam server whose last check is a day old, and none
    while any job runs (two SteamCMD sessions on one SteamCMD folder can collide). Its id, or None."""
    if jobs.active_jobs():
        return None
    for inst in database.list_instances_sync():
        driver = driver_for(inst)
        if installed_build(inst, driver) is None:
            continue
        last = _last_check(inst)
        if last is not None and now.astimezone() - last < CHECK_EVERY:
            continue
        check(inst, cfg, driver, now)
        return inst["id"]
    return None
