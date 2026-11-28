"""Verified SteamCMD installs (design D5).

Facts this module relies on come from recorded real output (tests/fixtures/steamcmd/README.md):
the result is one English line printed when SteamCMD exits (stdout is buffered when piped), other
lines are localised and never matched, live progress comes from SteamCMD's own content log and the
install folder, and the app manifest tells whether the app is fully installed.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# --- Result line ------------------------------------------------------------------------------

_SUCCESS = re.compile(r"^Success! App '(\d+)' (fully installed|already up to date)\.\s*$")
_FAILURE = re.compile(r"^ERROR! Failed to install app '(\d+)' \((.+)\)\s*$")


@dataclass(frozen=True)
class Result:
    outcome: str | None      # "installed", "up_to_date", "failed" or None (no result line)
    reason: str | None = None  # SteamCMD's failure reason, e.g. "No subscription"


def parse_result(text: str, app_id: int) -> Result:
    """The outcome SteamCMD printed for ``app_id``; the last result line wins."""
    result = Result(None)
    for raw in text.splitlines():
        line = raw.strip()
        if (match := _SUCCESS.match(line)) and int(match.group(1)) == app_id:
            result = Result("installed" if match.group(2) == "fully installed" else "up_to_date")
        elif (match := _FAILURE.match(line)) and int(match.group(1)) == app_id:
            result = Result("failed", match.group(2))
    return result


# --- Content log (SteamCMD's live, English, timestamped log) ----------------------------------

_CONTENT = re.compile(r"^\[[^\]]+\]\s+AppID (\d+) (.*)$")


def content_log_phase(line: str, app_id: int) -> str | None:
    """The phase a content-log line reports for ``app_id``, or None if it reports none."""
    match = _CONTENT.match(line.strip())
    if not match or int(match.group(1)) != app_id:
        return None
    rest = match.group(2)
    if rest.startswith("finished update"):
        return "finished"
    if not rest.startswith("App update changed :"):
        return None
    flags = {flag.strip() for flag in rest.split(":", 1)[1].split(",") if flag.strip()}
    if "Committing" in flags:
        return "committing"
    if "Verifying Staged" in flags:
        return "verifying"
    if "Downloading" in flags:
        return "downloading"
    if "Verifying Installed" in flags:
        return "checking"          # comparing the files already on disk before downloading
    if "Reconfiguring" in flags:
        return "preparing"
    return None


# --- App manifest (Valve KeyValues) -----------------------------------------------------------

_TOKEN = re.compile(r'\s*(?:(//[^\n]*)|("(?:[^"\\]|\\.)*")|(\{)|(\}))', re.S)
_ESCAPES = {"\\\\": "\\", '\\"': '"', "\\n": "\n", "\\t": "\t"}


def parse_keyvalues(text: str) -> dict:
    """Parse Valve KeyValues text (quoted keys and values, braces). Raises ValueError if malformed."""
    tokens: list[str] = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        match = _TOKEN.match(text, pos)
        if not match:
            raise ValueError(f"unexpected character at offset {pos}")
        pos = match.end()
        comment, quoted, opening, closing = match.groups()
        if comment:
            continue
        if quoted:
            tokens.append("s" + re.sub(r"\\.", lambda m: _ESCAPES.get(m.group(0), m.group(0)), quoted[1:-1]))
        else:
            tokens.append("{" if opening else "}")

    def block(index: int, top: bool) -> tuple[dict, int]:
        result: dict = {}
        while index < len(tokens):
            token = tokens[index]
            if token == "}":
                if top:
                    raise ValueError("unbalanced closing brace")
                return result, index + 1
            if not token.startswith("s"):
                raise ValueError("expected a key")
            key = token[1:]
            if index + 1 >= len(tokens):
                raise ValueError(f"key {key!r} has no value")
            nxt = tokens[index + 1]
            if nxt == "{":
                result[key], index = block(index + 2, False)
            elif nxt.startswith("s"):
                result[key] = nxt[1:]
                index += 2
            else:
                raise ValueError(f"key {key!r} has no value")
        if not top:
            raise ValueError("unterminated block")
        return result, index

    return block(0, True)[0]


@dataclass(frozen=True)
class ManifestState:
    state_flags: int
    update_result: int | None
    bytes_to_stage: int | None
    bytes_downloaded: int | None

    @property
    def fully_installed(self) -> bool:
        return self.state_flags == 4


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def read_manifest(path: str | Path) -> ManifestState | None:
    """The state recorded in an ``appmanifest_<id>.acf``, or None if it is missing or unreadable."""
    try:
        app = parse_keyvalues(Path(path).read_text(encoding="utf-8", errors="replace"))["AppState"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    flags = _int(app.get("StateFlags"))
    if flags is None:
        return None
    return ManifestState(flags, _int(app.get("UpdateResult")), _int(app.get("BytesToStage")),
                         _int(app.get("BytesDownloaded")))


def manifest_path(install_dir: str | Path, app_id: int) -> Path:
    return Path(install_dir) / "steamapps" / f"appmanifest_{app_id}.acf"


# --- Progress ---------------------------------------------------------------------------------

def progress_percent(bytes_on_disk: int, bytes_to_stage: int | None) -> float | None:
    """Bytes in the install folder against the total; capped at 99 until the result is known."""
    if not bytes_to_stage:
        return None
    return round(min(99.0, 100.0 * bytes_on_disk / bytes_to_stage), 1)


# --- The install job --------------------------------------------------------------------------

BASE_ARGS = ["+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1"]
LAST_LINES = 15


@dataclass
class InstallRequest:
    server_id: int
    kind: str                      # "install", "update" or "repair"
    app_id: int
    install_dir: Path
    server_executable: str | None
    steamcmd: list[str]            # the command that runs SteamCMD (tests: a fake with sys.executable)
    steamcmd_dir: Path             # its folder: working directory and logs/content_log.txt
    data_dir: Path                 # the panel's data folder (job logs)
    stall_seconds: float = 20 * 60
    retry_delays: tuple[float, ...] = (10.0, 30.0)
    sample_interval: float = 2.0
    max_warmups: int = 3


def is_installed(install_dir: str | Path, app_id: int, server_executable: str | None) -> bool:
    """A complete manifest for the app and, when declared, the server executable on disk."""
    state = read_manifest(manifest_path(install_dir, app_id))
    if not (state and state.fully_installed):
        return False
    return server_executable is None or (Path(install_dir) / server_executable).is_file()


def download_args(request: InstallRequest, installed_before: bool) -> list[str]:
    validate = request.kind == "repair" or (request.kind == "install" and not installed_before)
    args = BASE_ARGS + ["+force_install_dir", str(request.install_dir), "+login", "anonymous",
                        "+app_update", str(request.app_id)]
    return args + (["validate"] if validate else []) + ["+quit"]


def _folder_bytes(folder: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.stat(os.path.join(root, name)).st_size
            except OSError:
                continue
    return total


class _ContentLog:
    """New lines of SteamCMD's own log since the session started."""

    def __init__(self, path: Path):
        self.path = path
        self.offset = path.stat().st_size if path.exists() else 0

    def new_lines(self) -> list[str]:
        try:
            size = self.path.stat().st_size
        except OSError:
            return []
        if size < self.offset:
            self.offset = 0
        if size == self.offset:
            return []
        with open(self.path, "rb") as handle:
            handle.seek(self.offset)
            data = handle.read()
        last_newline = data.rfind(b"\n")
        if last_newline < 0:
            return []
        self.offset += last_newline + 1
        return [line for line in data[:last_newline].decode("utf-8", errors="replace").splitlines() if line.strip()]


@dataclass
class _Session:
    exit_code: int
    stdout: str


def _last_lines(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-LAST_LINES:])


def _run_steamcmd(request: InstallRequest, args: list[str], log, monitor=None) -> _Session:
    """Run one SteamCMD session; ``monitor()`` is called every sample interval while it runs."""
    log.write("$ steamcmd " + " ".join(args))
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(request.steamcmd + args, cwd=request.steamcmd_dir, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=creationflags)
    chunks: list[bytes] = []

    def read():
        for chunk in iter(lambda: proc.stdout.read(4096), b""):
            chunks.append(chunk)
        proc.stdout.close()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    while True:
        try:
            exit_code = proc.wait(timeout=request.sample_interval)
            break
        except subprocess.TimeoutExpired:
            if monitor:
                monitor()
    reader.join(timeout=30)
    if monitor:
        monitor()
    text = b"".join(chunks).decode("utf-8", errors="replace")
    for line in text.splitlines():
        if line.strip():
            log.write(line.strip(), source="steamcmd")
    log.write(f"SteamCMD exited with code {exit_code}")
    return _Session(exit_code, text)


def run_install_job(job_id: int, request: InstallRequest) -> dict:
    """Run a queued install/update/repair job to the end and return the final job record."""
    from core import jobs, messages, runtime
    from core.logfiles import LogWriter, job_log_path
    from core.runtime import InvalidTransition, State

    log_path = job_log_path(request.data_dir, job_id)
    jobs.set_log_path(job_id, str(log_path))
    jobs.start_job(job_id)
    log = LogWriter(log_path)
    log.write(f"Job {job_id}: {request.kind} of app {request.app_id} into {request.install_dir}")
    installed_before = is_installed(request.install_dir, request.app_id, request.server_executable)
    runtime.get_runtime(request.server_id, initial=State.STOPPED if installed_before else State.NOT_INSTALLED)
    try:
        runtime.transition(request.server_id, State.INSTALLING)
    except InvalidTransition as exc:
        state = exc.current.value if exc.current else "unknown"
        result = messages.message("job.failed.server_not_stopped", state=state)
        log.write(f"Job failed: {messages.render(result)}")
        log.close()
        return jobs.finish_job(job_id, "failed", result)

    status, result = "failed", None
    try:
        status, result = _attempt(job_id, request, installed_before, log)
    except Exception as exc:  # never leave a job running or the server locked in "installing"
        logger.exception("Install job %s failed unexpectedly", job_id)
        status, result = "failed", messages.message("job.failed.internal", detail=repr(exc))
    finally:
        installed = is_installed(request.install_dir, request.app_id, request.server_executable)
        runtime.transition(request.server_id, State.STOPPED if installed else State.NOT_INSTALLED)
        log.write(f"Job {status}: {messages.render(result)}")
        log.close()
    return jobs.finish_job(job_id, status, result)


def _attempt(job_id: int, request: InstallRequest, installed_before: bool, log) -> tuple[str, dict]:
    from core import jobs, messages

    warmup = None
    for _ in range(request.max_warmups):
        warmup = _run_steamcmd(request, ["+quit"], log)
        if warmup.exit_code == 0:
            break
    else:
        return "failed", messages.message("job.failed.steamcmd_not_ready", code=warmup.exit_code)

    content_log = _ContentLog(request.steamcmd_dir / "logs" / "content_log.txt")
    baseline = _folder_bytes(request.install_dir) if request.install_dir.exists() else 0
    first_install = request.kind == "install" and not installed_before

    def monitor():
        phase = None
        for line in content_log.new_lines():
            log.write(line, source="steamcmd-log")
            phase = content_log_phase(line, request.app_id) or phase
        progress = None
        if first_install:
            manifest = read_manifest(manifest_path(request.install_dir, request.app_id))
            if manifest and request.install_dir.exists():
                progress = progress_percent(max(0, _folder_bytes(request.install_dir) - baseline), manifest.bytes_to_stage)
        if phase or progress is not None:
            jobs.update_progress(job_id, progress=progress, phase=phase)

    session = _run_steamcmd(request, download_args(request, installed_before), log, monitor)
    outcome = parse_result(session.stdout, request.app_id)
    if outcome.outcome in ("installed", "up_to_date"):
        manifest = read_manifest(manifest_path(request.install_dir, request.app_id))
        if not (manifest and manifest.fully_installed):
            return "failed", messages.message("job.failed.not_downloaded")
        if request.server_executable and not (request.install_dir / request.server_executable).is_file():
            return "failed", messages.message("job.failed.executable_missing", executable=request.server_executable)
        jobs.update_progress(job_id, progress=100.0, phase="finished", force=True)
        key = "job.succeeded.installed" if outcome.outcome == "installed" else "job.succeeded.up_to_date"
        return "succeeded", messages.message(key)
    if outcome.outcome == "failed":
        return "failed", messages.message("job.failed.steamcmd", reason=outcome.reason,
                                          last_lines=_last_lines(session.stdout))
    return "failed", messages.message("job.failed.no_result", attempts=1, last_lines=_last_lines(session.stdout))