"""Single source of truth for where config.yaml lives and how it is read and written.

Spec: openspec capability ``panel-config``. Every component (web app, launcher, settings page,
SteamCMD path persistence, manage.py) goes through this module, so tests and operators can point
the panel at another file with the ``GAMEHUB_CONFIG`` environment variable.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import yaml

CONFIG_ENV = "GAMEHUB_CONFIG"
APP_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = APP_DIR / "config.yaml"


class ConfigError(Exception):
    """A configuration problem with a message meant for the operator (what happened + what to do).

    ``message`` optionally carries the same text as a catalog message (key + params), so the web
    panel can show it in the reader's language; the command line prints the English ``str()``.
    """

    def __init__(self, text: str, message: dict | None = None):
        super().__init__(text)
        self.message = message


def resolve_config_path() -> Path:
    """``GAMEHUB_CONFIG`` when set and not blank, otherwise ``<app folder>/config.yaml``; absolute."""
    value = os.environ.get(CONFIG_ENV, "").strip()
    if not value:
        return DEFAULT_CONFIG
    return Path(os.path.abspath(os.path.expanduser(value)))


def load_config(path: Path) -> dict:
    """Read and validate the configuration file, raising ``ConfigError`` with a clear message."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(
            f"Configuration file not found: {path}. Create it (start from the project's "
            f"config.yaml) or set {CONFIG_ENV} to the file you want to use."
        )
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Configuration file {path} cannot be read: {exc}. Check its permissions and encoding (UTF-8).") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark is not None else ""
        problem = getattr(exc, "problem", None) or "syntax error"
        raise ConfigError(f"Invalid YAML in {path}{where}: {problem}. Fix the file and start the panel again.") from exc
    if not isinstance(data, dict) or not data:
        raise ConfigError(
            f"Configuration file {path} does not have the expected format: its top level must be a "
            f"mapping with sections such as 'app' and 'paths'."
        )
    return data


def save_config(cfg: dict, path: Path) -> None:
    """Write ``cfg`` atomically: the file ends up with the old or the new content, never partial."""
    path = Path(path)
    text = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, default_flow_style=False)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as tmp:
            tmp_name = tmp.name
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, path)
        tmp_name = None
    except OSError as exc:
        reason = exc.strerror or str(exc)
        raise ConfigError(
            f"Could not save the configuration to {path}: {reason}. Check free disk space and that the "
            f"panel can write to that folder; the previous settings are unchanged.",
            {"key": "settings.save_failed", "params": {"path": str(path), "reason": reason}},
        ) from exc
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
