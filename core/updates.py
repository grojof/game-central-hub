"""Updating the panel from its own page (spec panel-updates; change panel-updates D3-D6).

The panel asks GitHub for the latest published release of this project (once a day while the
daily check is on, and on Check now), stores what it learned in ``<data>/update-check.json``, and,
when the operator presses Update, downloads the release package, verifies it, backs up ``app`` and
``data`` like deploy.bat, and starts the package's updater outside the panel's service.

Every request goes through ``OPEN`` (tests replace it; the conftest refuses the real one): only
HTTPS, only GitHub, with a fixed URL for the check and a bounded size and time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Callable
from urllib.parse import urlsplit

import psutil

import database
from core import game_process, https, jobs, messages, process_watch, version
from core.server_service import Refused

logger = logging.getLogger(__name__)

REPOSITORY = "grojof/game-central-hub"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "game-central-hub"}
TIMEOUT_S = 10
ANSWER_LIMIT = 1024 * 1024
NOTES_LIMIT = 20_000
_TAG = re.compile(r"v(\d+\.\d+\.\d+)")
_SHA256 = re.compile(r"sha256:([0-9a-f]{64})")


class NotInstallable(Exception):
    """The latest release has no package this panel can install (no asset, or no digest)."""


def _open(url: str, headers: dict, timeout: float):
    return https.urlopen(url, headers, timeout)   # certificates verified by Windows (change update-safety D3)


OPEN: Callable[[str, dict, float], Any] = _open


@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    notes: str
    url: str
    asset_name: str
    asset_url: str
    size: int
    sha256: str

    def to_json(self) -> dict:
        return dict(self.__dict__)


def parse_release(data: dict) -> Release | None:
    """The release GitHub answered, or None when it is not a published vX.Y.Z version. Raises
    NotInstallable when it is one but has no package of this project with a SHA256 digest."""
    tag = str(data.get("tag_name") or "")
    match = _TAG.fullmatch(tag)
    if not match or data.get("draft") or data.get("prerelease"):
        return None
    version = match.group(1)
    name = f"game-central-hub-{version}.zip"
    asset = next((a for a in data.get("assets") or [] if a.get("name") == name), None)
    if asset is None:
        raise NotInstallable(f"release {tag} has no {name}")
    digest = _SHA256.fullmatch(str(asset.get("digest") or ""))
    if digest is None:
        raise NotInstallable(f"GitHub publishes no SHA256 digest for {name}")
    notes = str(data.get("body") or "")
    if len(notes) > NOTES_LIMIT:
        notes = notes[:NOTES_LIMIT] + "…"
    return Release(version=version, tag=tag, notes=notes, url=str(data.get("html_url") or ""), asset_name=name,
                   asset_url=str(asset.get("browser_download_url") or ""), size=int(asset.get("size") or 0),
                   sha256=digest.group(1))


# --- The check (D3) --------------------------------------------------------------------------

CHECK_EVERY = timedelta(hours=24)


def check_file(cfg: dict) -> Path:
    return Path(cfg["paths"]["data"]) / "update-check.json"


def _write_json(path: Path, data: dict) -> None:
    """Write atomically: a reader sees the old file or the new one, never half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(part, path)


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def stored(cfg: dict) -> dict | None:
    """The result of the last check: ``checked_at``, ``release`` (or None) and ``error`` (or None)."""
    return _read_json(check_file(cfg))


def _now() -> datetime:
    return datetime.now().astimezone()


def fetch_latest() -> Release | None:
    with OPEN(LATEST_URL, HEADERS, TIMEOUT_S) as response:
        body = response.read(ANSWER_LIMIT + 1)
    if len(body) > ANSWER_LIMIT:
        raise ValueError("the answer is larger than expected")
    data = json.loads(body.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("the answer is not a release")
    return parse_release(data)


def check(cfg: dict, now: datetime | None = None) -> dict:
    """Ask GitHub now and store what it answered (spec "The panel checks for a newer version");
    ``now`` is the time recorded (the scheduler's clock), the real time by default."""
    release, error = None, None
    try:
        release = fetch_latest()
    except NotInstallable as exc:
        error = messages.message("update.no_package", reason=str(exc))
    except (OSError, ValueError) as exc:            # URLError, timeouts, TLS and JSON errors
        error = messages.message("update.check_failed", reason=str(getattr(exc, "reason", None) or exc))
    if error:
        logger.warning("Update check: %s", messages.render(error))
    record = {"checked_at": (now.astimezone() if now else _now()).isoformat(timespec="seconds"),
              "release": release.to_json() if release else None, "error": error}
    _write_json(check_file(cfg), record)
    return record


def check_enabled(cfg: dict) -> bool:
    return bool((cfg.get("app") or {}).get("check_updates", True))


def check_if_due(now: datetime, cfg: dict) -> bool:
    """The daily check: ask when it is on and the last check is a day old or missing."""
    if not check_enabled(cfg):
        return False
    last = (stored(cfg) or {}).get("checked_at")
    try:
        last_at = datetime.fromisoformat(last) if last else None
    except ValueError:
        last_at = None
    if last_at is not None and now.astimezone() - last_at < CHECK_EVERY:
        return False
    check(cfg, now)
    return True


def available(cfg: dict) -> dict | None:
    """The release the last check found when it is newer than this installation (spec "A newer
    version is announced"); None otherwise, also after a failed check."""
    release = (stored(cfg) or {}).get("release")
    if not isinstance(release, dict) or in_progress(cfg):
        return None
    return release if version.is_newer(str(release.get("version")), version.installed()) else None


# --- Starting an update (D5) -----------------------------------------------------------------

SERVICE_NAME = "gamehub_service"
APP_DIR = version.APP_DIR              # the installed panel; its parent is the install root
RESULT_NAME = "update-result.json"
KEEP_BACKUPS = 5                       # as deploy.ps1 (-KeepAppBackups)
DOWNLOAD_TIMEOUT_S = 60
CHUNK = 1024 * 1024
REQUIRED_ENTRIES = ("VERSION", "setup/setup-server.ps1", "setup/update-panel.ps1")
_start_lock = threading.Lock()


def _running_as_service() -> bool:
    """Whether this panel is the gamehub_service service's (the WinSW wrapper starts Python)."""
    try:
        pid = psutil.win_service_get(SERVICE_NAME).pid()
    except Exception:          # no such service, no access, not Windows
        return False
    if not pid:
        return False
    me = psutil.Process()
    return pid == me.pid or any(parent.pid == pid for parent in me.parents())


def _free_space(path: Path) -> int:
    return shutil.disk_usage(path).free


SERVICE_CHECK: Callable[[], bool] = _running_as_service
FREE_SPACE: Callable[[Path], int] = _free_space
LAUNCH: Callable[..., Any] = game_process.launch


def install_root() -> Path:
    return Path(APP_DIR).parent


def result_file(cfg: dict) -> Path:
    return Path(cfg["paths"]["data"]) / RESULT_NAME


def last_result(cfg: dict) -> dict | None:
    """The last update started from the panel: ``status`` (running, succeeded or failed), ``from``,
    ``to``, times, ``log``, ``reason`` and the ``updater`` identity (D6)."""
    return _read_json(result_file(cfg))


def in_progress(cfg: dict) -> dict | None:
    """The running update, if its updater is still the process recorded; a ``running`` result whose
    updater is gone was interrupted and blocks nothing."""
    result = last_result(cfg)
    if not result or result.get("status") != "running":
        return None
    updater = result.get("updater") or {}
    try:
        identity = process_watch.Identity(int(updater["pid"]), float(updater["create_time"]), str(updater["exe"]))
    except (KeyError, TypeError, ValueError):
        return None
    return result if process_watch.matches(identity) else None


def _allowed(url: str) -> str | None:
    """None if ``url`` is HTTPS on GitHub, else the host (or scheme) that is not allowed."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https":
        return f"{parts.scheme}://{host}"
    if host == "github.com" or host.endswith(".githubusercontent.com"):
        return None
    return host or url


def download(release: dict, folder: Path) -> Path:
    """The release package in ``folder``, verified by size and SHA256 against what GitHub published;
    anything else is deleted and refused."""
    folder.mkdir(parents=True, exist_ok=True)
    name, size, expected = release["asset_name"], int(release["size"]), release["sha256"]
    bad = _allowed(release["asset_url"])
    if bad:
        raise Refused(messages.message("update.verify.source", host=bad), status=502)
    part, final = folder / (name + ".part"), folder / name
    digest, total = hashlib.sha256(), 0
    try:
        with OPEN(release["asset_url"], {"User-Agent": HEADERS["User-Agent"], "Accept": "application/octet-stream"},
                  DOWNLOAD_TIMEOUT_S) as response:
            bad = _allowed(response.geturl())
            if bad:
                raise Refused(messages.message("update.verify.source", host=bad), status=502)
            with open(part, "wb") as out:
                while True:
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > size:
                        raise Refused(messages.message("update.verify.size"), status=502)
                    digest.update(chunk)
                    out.write(chunk)
    except Refused:
        part.unlink(missing_ok=True)
        raise
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise Refused(messages.message("update.verify.download", reason=str(getattr(exc, "reason", None) or exc)),
                      status=502) from exc
    if total != size or digest.hexdigest() != expected:
        part.unlink(missing_ok=True)
        raise Refused(messages.message("update.verify.digest"), status=502)
    os.replace(part, final)
    return final


def _unsafe(name: str, staging: Path) -> bool:
    posix = name.replace(chr(92), "/")
    path = PurePosixPath(posix)
    if posix.startswith("/") or ":" in posix or ".." in path.parts:
        return True
    return not (staging / posix).resolve().is_relative_to(staging.resolve())


_REVISION = re.compile(r"""^revision\s*=\s*['"](\d{4})['"]""", re.MULTILINE)


def package_revision(folder: Path) -> str | None:
    """The newest database revision under ``folder/migrations/versions``, read as text (the files
    are never imported); None when there is none to read."""
    found = []
    for path in (Path(folder) / "migrations" / "versions").glob("*.py"):
        try:
            match = _REVISION.search(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if match:
            found.append(match.group(1))
    return max(found, key=int) if found else None


def unpack(package: Path, staging: Path, expected: str, installed_revision: str | None = None) -> Path:
    """Check the package's entries and unpack it into ``staging``; a package that is not a complete,
    safe release of ``expected``, or that would go back to an older database than
    ``installed_revision`` (change update-safety D1), is refused and deleted."""
    if staging.exists():
        shutil.rmtree(staging)
    try:
        with zipfile.ZipFile(package) as zf:
            names = zf.namelist()
            for name in names:
                if _unsafe(name, staging):
                    raise Refused(messages.message("update.verify.unsafe_entry", entry=name), status=422)
            present = {name.replace(chr(92), "/") for name in names}
            missing = [entry for entry in REQUIRED_ENTRIES if entry not in present]
            if missing:
                raise Refused(messages.message("update.verify.incomplete", missing=missing[0]), status=422)
            found = zf.read("VERSION").decode("utf-8", errors="replace").strip()
            if found != expected:
                raise Refused(messages.message("update.verify.version", found=found[:40], expected=expected), status=422)
            zf.extractall(staging)
        newest = package_revision(staging)
        if newest is None:
            raise Refused(messages.message("update.verify.incomplete", missing="migrations/versions"), status=422)
        if installed_revision and int(newest) < int(installed_revision):
            raise Refused(messages.message("update.verify.older_schema", found=newest, installed=installed_revision),
                          status=422)
    except Refused:
        package.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        raise
    except (OSError, zipfile.BadZipFile) as exc:
        package.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        raise Refused(messages.message("update.verify.download", reason=str(exc)), status=502) from exc
    return staging


_SKIPPED = {".venv", "__pycache__"}


def _copy_database(path: Path, into: zipfile.ZipFile, entry: str) -> None:
    """A consistent copy of a SQLite database the panel has open (its backup API)."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.db"
        source = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        target = sqlite3.connect(copy)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        into.write(copy, entry)


def backup(app_dir: Path, data_dir: Path, root: Path) -> Path:
    """Copy ``app`` and ``data`` into ``<root>/deploy/backups/app-<stamp>.zip``, the layout
    deploy.ps1 makes and its rollback (option 9) reads, keeping the newest KEEP_BACKUPS."""
    folder = root / "deploy" / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"app-{datetime.now():%Y%m%d_%H%M%S}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, prefix in ((app_dir, "app"), (data_dir, "data")):
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                rel = path.relative_to(base)
                if not path.is_file() or _SKIPPED & set(rel.parts):
                    continue
                entry = f"{prefix}/{rel.as_posix()}"
                if path.suffix == ".db":
                    _copy_database(path, zf, entry)
                    continue
                if path.name.endswith((".db-wal", ".db-shm")):
                    continue                    # part of the database copy above
                try:
                    zf.write(path, entry)
                except OSError as exc:          # a file the running panel holds open, as in deploy.ps1
                    logger.info("Update backup: skipped %s (%s)", entry, exc)
    for old in sorted(folder.glob("app-*.zip"), reverse=True)[KEEP_BACKUPS:]:
        old.unlink(missing_ok=True)
    return target


def _powershell() -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def start_update(cfg: dict) -> dict:
    """Start updating to the newer release (spec "Updating is refused when it is not safe", "Only a
    verified package is installed", "An update is backed up and runs outside the panel"). Raises
    Refused, having changed nothing, when it cannot; returns the ``running`` result otherwise."""
    if not _start_lock.acquire(blocking=False):
        raise Refused(messages.message("update.refused.running"))
    try:
        active = jobs.active_jobs()
        if active:
            raise Refused(messages.message("update.refused.job", job=active[0]["id"]))
        if in_progress(cfg):
            raise Refused(messages.message("update.refused.running"))
        if not SERVICE_CHECK():
            raise Refused(messages.message("update.refused.not_service"))
        record = check(cfg)
        if record["error"]:
            raise Refused(record["error"])
        release = available(cfg)
        if not release:
            raise Refused(messages.message("update.refused.no_release"))
        root, app_dir, data_dir = install_root(), Path(APP_DIR), Path(cfg["paths"]["data"])
        if FREE_SPACE(root) < 3 * int(release["size"]):
            raise Refused(messages.message("update.refused.disk", path=str(root)))

        folder = root / "deploy" / "updates"
        package = download(release, folder)
        staging = unpack(package, folder / f"staging-{release['version']}", release["version"],
                         database.current_revision())
        copy = backup(app_dir, data_dir, root)
        logs = root / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        log = logs / f"update-{datetime.now():%Y%m%d_%H%M%S}.log"
        current = version.installed()
        result = {"status": "running", "from": current.number or "development", "to": release["version"],
                  "started_at": _now().isoformat(timespec="seconds"), "finished_at": None, "log": str(log),
                  "backup": str(copy), "reason": None, "updater": None}
        _write_json(result_file(cfg), result)
        command = [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass",
                   "-File", str(staging / "setup" / "update-panel.ps1"),
                   "-Package", str(staging), "-Backup", str(copy), "-InstallRoot", str(root), "-AppDir", str(app_dir),
                   "-ServiceName", SERVICE_NAME, "-ResultFile", str(result_file(cfg)), "-From", result["from"]]
        port = (cfg.get("app") or {}).get("port")
        if isinstance(port, int) and port > 0:     # the updater checks the new version answers there
            command += ["-Port", str(port)]
        try:
            info = LAUNCH(command, cwd=staging, console_log=log)
        except Exception as exc:
            result_file(cfg).unlink(missing_ok=True)
            raise Refused(messages.message("update.refused.launch", reason=str(exc)), status=500) from exc
        result["updater"] = {"pid": info.pid, "create_time": info.create_time, "exe": info.exe}
        _write_json(result_file(cfg), result)
        logger.info("Updating the panel from %s to %s (log %s)", result["from"], result["to"], log)
        return result
    finally:
        _start_lock.release()


# --- The result, as the panel shows it (D6, D7) ----------------------------------------------

def status(cfg: dict) -> tuple[str | None, str | None]:
    """The last update's status (running, succeeded, failed, or interrupted when a running one's
    updater is gone) and the version it went to."""
    result = last_result(cfg)
    if not result:
        return None, None
    state = result.get("status")
    if state == "running" and in_progress(cfg) is None:
        state = "interrupted"
    return state, result.get("to")


def result_message(cfg: dict) -> tuple[str, messages.Message] | None:
    """The last update as a stored message for the System page, with its status."""
    result = last_result(cfg)
    if not result:
        return None
    state, to = status(cfg)
    log = str(result.get("log") or "")
    at = str(result.get("finished_at") or result.get("started_at") or "")
    if state == "succeeded":
        return state, messages.message("update.succeeded", at=at, old=str(result.get("from") or ""), version=str(to))
    if state == "failed":
        return state, messages.message("update.failed", at=at, version=str(to), reason=str(result.get("reason") or ""), log=log)
    if state == "running":
        return state, messages.message("update.running", version=str(to))
    return "interrupted", messages.message("update.interrupted", version=str(to), log=log)
