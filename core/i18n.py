"""The panel's languages: one TOML catalog per language under ``locales/`` (design D1, D2).

English (``en.toml``) is the source; every other file translates the same keys. A catalog maps
dotted keys to a text with ``{name}`` placeholders, or to a plural entry: a table whose keys are
CLDR plural categories (``one``, ``other``...) and that always has ``other``. Languages are the
files present; ``check_complete`` lists what a translation is missing or gets wrong, and the test
suite fails on any problem.
"""

from __future__ import annotations

import re
import string
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from functools import lru_cache
from pathlib import Path

from babel import Locale, UnknownLocaleError
from babel.dates import format_date, format_time
from babel.numbers import format_decimal, format_percent

LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
SOURCE = "en"
PLURAL_CATEGORIES = frozenset({"zero", "one", "two", "few", "many", "other"})
_SEGMENT = re.compile(r"[a-z0-9_]+")

Entry = str | dict[str, str]


class CatalogError(Exception):
    """A catalog file is missing, unreadable or malformed."""


@dataclass(frozen=True)
class Catalog:
    code: str
    name: str
    texts: dict[str, Entry]


def placeholders(entry: Entry) -> set[str]:
    """Named placeholders of a text, or of all the forms of a plural entry together."""
    forms = entry.values() if isinstance(entry, dict) else [entry]
    return {field for form in forms for _, field, _, _ in string.Formatter().parse(form) if field}


def plural_forms(code: str) -> frozenset[str]:
    """The CLDR plural categories a language uses (``other`` always included)."""
    return frozenset(_locale(code).plural_form.tags) | {"other"}


def _is_plural(table: dict) -> bool:
    return bool(table) and set(table) <= PLURAL_CATEGORIES and all(isinstance(v, str) for v in table.values())


def _flatten(table: dict, prefix: str, out: dict[str, Entry], filename: str) -> None:
    for name, value in table.items():
        key = f"{prefix}.{name}" if prefix else name
        if not _SEGMENT.fullmatch(name):
            raise CatalogError(f"{filename}: key {key!r} must use only a-z, 0-9 and _")
        if isinstance(value, str):
            if not value.strip():
                raise CatalogError(f"{filename}: {key} is empty")
            out[key] = value
        elif isinstance(value, dict) and _is_plural(value):
            if "other" not in value:
                raise CatalogError(f"{filename}: plural entry {key} needs an 'other' form")
            for form, text in value.items():
                if not text.strip():
                    raise CatalogError(f"{filename}: {key}.{form} is empty")
            out[key] = dict(value)
        elif isinstance(value, dict):
            if set(value) & PLURAL_CATEGORIES and any(isinstance(v, str) for k, v in value.items()
                                                      if k in PLURAL_CATEGORIES):
                raise CatalogError(f"{filename}: {key} mixes plural forms with other keys")
            _flatten(value, key, out, filename)
        else:
            raise CatalogError(f"{filename}: {key} must be a text, a plural entry or a group")


def load_catalog(path: Path) -> Catalog:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise CatalogError(f"{path.name}: {exc}") from exc
    meta = data.pop("_meta", {})
    name = meta.get("name") if isinstance(meta, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise CatalogError(f"{path.name}: _meta.name (the language's own name) is required")
    texts: dict[str, Entry] = {}
    _flatten(data, "", texts, path.name)
    return Catalog(code=path.stem, name=name, texts=texts)


def load_catalogs(folder: Path = LOCALES_DIR) -> dict[str, Catalog]:
    catalogs = {path.stem: load_catalog(path) for path in sorted(Path(folder).glob("*.toml"))}
    if SOURCE not in catalogs:
        raise CatalogError(f"{Path(folder) / 'en.toml'} is missing: English is the source language")
    return catalogs


def check_complete(catalogs: dict[str, Catalog], extra_source: dict[str, Entry] | None = None) -> list[str]:
    """Everything a translation is missing or gets wrong compared with English.

    ``extra_source`` adds English texts that live outside ``en.toml`` (the game drivers' texts,
    design D4), so their translations are checked the same way.
    """
    source = {**catalogs[SOURCE].texts, **(extra_source or {})}
    problems: list[str] = []
    for code, catalog in sorted(catalogs.items()):
        if code == SOURCE:
            continue
        allowed = plural_forms(code)
        for key, english in source.items():
            if key not in catalog.texts:
                problems.append(f"{code}: missing {key}")
                continue
            translated = catalog.texts[key]
            if isinstance(english, dict) != isinstance(translated, dict):
                problems.append(f"{code}: {key} must "
                                + ("have plural forms like English" if isinstance(english, dict)
                                   else "be a single text like English"))
                continue
            if isinstance(translated, dict):
                for form in sorted(set(translated) - allowed):
                    problems.append(f"{code}: {key} has plural form {form!r}, which {code} does not use")
            expected, found = placeholders(english), placeholders(translated)
            if expected != found:
                extra = ", ".join(f"{{{p}}}" for p in sorted(found - expected))
                lost = ", ".join(f"{{{p}}}" for p in sorted(expected - found))
                detail = (f"uses {extra} instead of {lost}" if extra and lost
                          else f"drops {lost}" if lost else f"adds {extra}")
                problems.append(f"{code}: {key} {detail}")
        for key in sorted(set(catalog.texts) - set(source)):
            problems.append(f"{code}: {key} is not in English")
    return problems


@lru_cache(maxsize=1)
def catalogs() -> dict[str, Catalog]:
    """The repository catalogs, loaded once."""
    return load_catalogs(LOCALES_DIR)


def languages() -> dict[str, str]:
    """Supported language codes and their own names, English first."""
    found = catalogs()
    return {code: found[code].name for code in [SOURCE, *sorted(c for c in found if c != SOURCE)]}


def _entry(lang: str, key: str) -> Entry:
    found = catalogs()
    catalog = found.get(lang) or found[SOURCE]
    entry = catalog.texts.get(key)
    if entry is None:
        entry = found[SOURCE].texts[key]   # KeyError: a key no catalog has is a programming error
    return entry


def _form(lang: str, entry: Entry, params: dict) -> str:
    if isinstance(entry, str):
        return entry
    if "count" not in params:
        raise ValueError("a plural text needs a 'count' parameter")
    try:
        category = _locale(lang if lang in catalogs() else SOURCE).plural_form(params["count"])
    except (TypeError, ValueError):
        category = "other"
    return entry.get(category, entry["other"])


def _shown(lang: str, params: dict) -> dict:
    """Parameters as shown: a parameter named ``state`` holds a server state and is translated, a
    ``reason`` that is a stored message is rendered, an ``at`` timestamp is formatted, and a number
    named ``*_bytes`` is shown as a size, all in ``lang``."""
    shown = dict(params)
    state = params.get("state")
    if isinstance(state, str):
        try:
            shown["state"] = _form(lang, _entry(lang, f"state.{state}"), {})
        except KeyError:
            pass
    reason = params.get("reason")
    if isinstance(reason, dict) and "key" in reason:
        shown["reason"] = render(lang, reason)
    if isinstance(params.get("at"), str):
        shown["at"] = fmt_datetime(lang, params["at"])
    for name, value in params.items():          # sizes, e.g. free_bytes: "1.5 GB" / "1,5 GB"
        if name.endswith("_bytes") and isinstance(value, int) and not isinstance(value, bool):
            shown[name] = fmt_size(lang, value)
    return shown


def t(lang: str, key: str, /, **params) -> str:
    """The text of ``key`` in ``lang`` (English when the language is not supported)."""
    return _form(lang, _entry(lang, key), params).format(**_shown(lang, params))


def render(lang: str, msg: dict | None) -> str:
    """A stored message (key + params) in ``lang``.

    Stored messages outlive code versions: a key this version does not know becomes a generic text
    with the stored details, and a template whose parameters no longer match is shown unfilled.
    """
    if not msg:
        return ""
    key = str(msg.get("key", ""))
    params = msg.get("params") or {}
    try:
        entry = _entry(lang, key)
    except KeyError:
        details = ", ".join(f"{name}={value}" for name, value in sorted(params.items())) or "-"
        return t(lang, "message.unknown", key=key, details=details)
    try:
        template = _form(lang, entry, params)
    except ValueError:
        template = entry["other"]
    try:
        return template.format(**_shown(lang, params))
    except (KeyError, IndexError, ValueError):
        return template


# --- formatting (design D3) -------------------------------------------------------------------

@lru_cache(maxsize=32)
def _locale(lang: str) -> Locale:
    """Babel's locale for ``lang``; English when Babel does not know the code."""
    try:
        return Locale.parse(lang)
    except (ValueError, TypeError, LookupError, UnknownLocaleError):
        return Locale.parse(SOURCE)


def _as_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    # SQLite's CURRENT_TIMESTAMP ("YYYY-MM-DD HH:MM:SS") is UTC without an offset.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def fmt_datetime(lang: str, value, tz: tzinfo | None = None) -> str:
    """Date and time in ``lang``'s conventions, in the server's local zone (or ``tz``).

    Text that is not a timestamp is returned unchanged; ``None`` gives an empty string.
    """
    moment = _as_datetime(value)
    if moment is None:
        return "" if value is None else str(value)
    local = moment.astimezone(tz)
    locale = _locale(lang)
    pattern = str(locale.datetime_formats["medium"])
    return (pattern.replace("{1}", format_date(local, "medium", locale=locale))
                   .replace("{0}", format_time(local, "short", locale=locale)))


def fmt_number(lang: str, value) -> str:
    return format_decimal(value, locale=_locale(lang))


def fmt_percent(lang: str, fraction) -> str:
    """``fraction`` 0..1 as a percentage (``0.42`` -> ``42 %`` in Spanish)."""
    return format_percent(fraction, locale=_locale(lang))


_SIZE_UNITS = ("KB", "MB", "GB", "TB")


def fmt_size(lang: str, size_bytes) -> str:
    """A size in binary units (1 KB = 1024 bytes, as the panel has always shown) with one decimal."""
    size = float(size_bytes or 0)
    if size < 1024:
        return f"{format_decimal(int(size), locale=_locale(lang))} B"
    unit = ""
    for unit in _SIZE_UNITS:
        size /= 1024
        if size < 1024 or unit == _SIZE_UNITS[-1]:
            break
    return f"{format_decimal(size, format='#,##0.0', locale=_locale(lang))} {unit}"
