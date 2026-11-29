"""Operator-facing messages stored as key + parameters and rendered when shown.

Code never builds finished sentences. It creates ``message(key, **params)`` — a small dict that is
stored as JSON (crash reasons, job results) and rendered in the reader's language when shown.
The texts live in the language catalogs under ``locales/`` (``core/i18n.py``); English is the
source, and ``manage.py`` prints the English rendering.
"""

from __future__ import annotations

import json
from typing import Any

from core import i18n

Message = dict[str, Any]   # {"key": str, "params": {name: value}}


def _english() -> dict[str, i18n.Entry]:
    return i18n.catalogs()[i18n.SOURCE].texts


def __getattr__(name: str) -> Any:
    # ``messages.CATALOG``: the English catalog, read lazily from locales/en.toml.
    if name == "CATALOG":
        return _english()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class MessageError(ValueError):
    """An error whose explanation is a catalog message, shown in the reader's language.

    ``str()`` is the English text (logs, command line); ``.message`` is the key + params.
    """

    def __init__(self, msg: Message):
        super().__init__(render(msg))
        self.message = msg


class MissingPathError(MessageError, FileNotFoundError):
    """A file or folder the operator named does not exist."""


def message(key: str, **params: Any) -> Message:
    """A message to store or show. Unknown keys and mismatched parameters are programming errors."""
    entry = _english()[key]
    expected = i18n.placeholders(entry)
    if isinstance(entry, dict):
        expected |= {"count"}
    missing = expected - params.keys()
    extra = params.keys() - expected
    if missing or extra:
        raise ValueError(f"message {key!r}: missing parameters {sorted(missing)}, extra parameters {sorted(extra)}")
    return {"key": key, "params": dict(params)}


def render(msg: Message | str | None, lang: str = i18n.SOURCE) -> str:
    """The text of a stored message in ``lang`` (see ``i18n.render``); plain text is returned as is
    (output lines of SteamCMD or of a game, which are never translated)."""
    if isinstance(msg, str):
        return msg
    return i18n.render(lang, msg)


def dumps(msg: Message | None) -> str | None:
    return None if msg is None else json.dumps(msg, ensure_ascii=False, sort_keys=True)


def loads(text: str | None) -> Message | None:
    if not text:
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return {"key": text, "params": {}}
    return value if isinstance(value, dict) and "key" in value else {"key": str(value), "params": {}}
