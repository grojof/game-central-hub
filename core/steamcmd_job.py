"""Verified SteamCMD installs (design D5).

Facts this module relies on come from recorded real output (tests/fixtures/steamcmd/README.md):
the result is one English line printed when SteamCMD exits (stdout is buffered when piped), other
lines are localised and never matched, live progress comes from SteamCMD's own content log and the
install folder, and the app manifest tells whether the app is fully installed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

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
