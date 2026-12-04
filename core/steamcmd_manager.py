import os
import re
import subprocess
import shutil
import tempfile
import zipfile
from pathlib import Path

from core import https
from core.messages import message

DEFAULT_GUIDE_URL = "https://developer.valvesoftware.com/wiki/SteamCMD"
STEAMCMD_ZIP_URL = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
DEFAULT_INSTALL_DIR = "C:/steamcmd"
DEFAULT_COMMON_PATHS = [
    "C:/steamcmd/steamcmd.exe",
    "C:/Program Files/SteamCMD/steamcmd.exe",
    "C:/Program Files (x86)/SteamCMD/steamcmd.exe",
    "/usr/games/steamcmd",
    "/usr/local/bin/steamcmd",
    "/opt/steamcmd/steamcmd.sh",
]


def _normalize_candidate(path_str: str) -> list[Path]:
    path = Path(path_str)
    if path.is_dir():
        if os.name == "nt":
            return [path / "steamcmd.exe"]
        return [path / "steamcmd.sh", path / "steamcmd"]
    return [path]


def _is_executable(path: Path) -> bool:
    return path.exists() and path.is_file()


def _ensure_writable_dir(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        test_file = path / "._write_test"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink(missing_ok=True)
        return True, ""
    except OSError as exc:
        return False, str(exc)


def _find_steamcmd_exe(install_dir: Path) -> Path | None:
    direct = install_dir / "steamcmd.exe"
    if _is_executable(direct):
        return direct
    for candidate in install_dir.rglob("steamcmd.exe"):
        if _is_executable(candidate):
            return candidate
    return None


def install_steamcmd(config: dict, install_dir: str | None = None) -> dict:
    """Download and initialise SteamCMD. ``message`` and the panel's own ``logs`` entries are
    catalog messages (key + params); SteamCMD's output lines are kept as plain text."""
    logs: list = []

    if os.name != "nt":
        return {
            "ok": False,
            "message": message("steamcmd.windows_only"),
            "logs": logs,
        }

    target_dir = Path(install_dir or DEFAULT_INSTALL_DIR)
    logs.append(message("steamcmd.target", path=str(target_dir)))

    writable, err = _ensure_writable_dir(target_dir)
    if not writable:
        return {
            "ok": False,
            "message": message("steamcmd.not_writable"),
            "error": err,
            "logs": logs,
        }

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            zip_path = Path(tmp_dir) / "steamcmd.zip"
            logs.append(message("steamcmd.downloading"))
            download_zip(zip_path)

            logs.append(message("steamcmd.extracting"))
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(target_dir)

        exe_path = _find_steamcmd_exe(target_dir)
        if not exe_path:
            return {
                "ok": False,
                "message": message("steamcmd.exe_missing"),
                "logs": logs,
            }

        logs.append(message("steamcmd.first_run"))
        result = subprocess.run(
            [str(exe_path), "+quit"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired, zipfile.BadZipFile) as exc:
        return {
            "ok": False,
            "message": message("steamcmd.install_failed"),
            "error": str(exc),
            "logs": logs,
        }

    output = (result.stdout or "").strip()
    err_output = (result.stderr or "").strip()
    if output:
        logs.append(output)
    if err_output:
        logs.append(err_output)

    # SteamCMD self-updates and relaunches on first run, which causes a non-zero
    # exit code even on success. Use file existence as the real success check.
    exe_ok = _is_executable(exe_path)
    config.setdefault("paths", {})["steamcmd"] = str(target_dir)
    return {
        "ok": exe_ok,
        "message": message("steamcmd.installed") if exe_ok else message("steamcmd.exe_missing"),
        "path": str(exe_path),
        "logs": logs,
    }


def _get_common_paths(config: dict) -> list[str]:
    common = config.get("steamcmd", {}).get("common_paths", [])
    return common or DEFAULT_COMMON_PATHS


def _candidate_paths(config: dict) -> list[Path]:
    checked: list[Path] = []
    configured = config.get("paths", {}).get("steamcmd")
    if configured:
        for candidate in _normalize_candidate(configured):
            if candidate not in checked:
                checked.append(candidate)

    auto_detect = config.get("paths", {}).get("steamcmd_auto_detect", True)
    if auto_detect:
        for raw in _get_common_paths(config):
            for candidate in _normalize_candidate(raw):
                if candidate not in checked:
                    checked.append(candidate)

    return checked


def _parse_version(output: str) -> str | None:
    for line in output.splitlines():
        if "SteamCMD" not in line:
            continue
        match = re.search(r"SteamCMD\s+([^\s]+)", line)
        if match:
            return match.group(1)
        match = re.search(r"version[:\s]+([0-9A-Za-z.\-]+)", line, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def _get_version(path: Path) -> str | None:
    try:
        result = subprocess.run(
            [str(path), "+quit"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    output = (result.stdout or "") + "\n" + (result.stderr or "")
    return _parse_version(output)


def download_zip(target: Path) -> None:
    """Download SteamCMD from Valve over HTTPS verified by Windows (core.https)."""
    with https.urlopen(STEAMCMD_ZIP_URL, {"User-Agent": "game-central-hub"}, 60) as response, open(target, "wb") as out:
        shutil.copyfileobj(response, out)


def detect_steamcmd(config: dict, include_version: bool = True) -> dict:
    checked_paths = _candidate_paths(config)
    guide_url = config.get("steamcmd", {}).get("installation_guide", DEFAULT_GUIDE_URL)

    detected_path: Path | None = None
    for path in checked_paths:
        if _is_executable(path):
            detected_path = path
            break

    if detected_path:
        version = _get_version(detected_path) if include_version else None
        status = message("steamcmd.detected")
    else:
        version = None
        status = message("steamcmd.not_detected")

    return {
        "detected": bool(detected_path),
        "path": str(detected_path) if detected_path else None,
        "version": version,
        "message": status,
        "guide_url": guide_url,
        "auto_detect": config.get("paths", {}).get("steamcmd_auto_detect", True),
        "checked_paths": [str(p) for p in checked_paths],
    }
