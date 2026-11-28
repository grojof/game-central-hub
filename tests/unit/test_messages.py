"""The English message catalog (design D15): keys with named parameters, stored as key + params."""

from __future__ import annotations

import re
import string
from pathlib import Path

import pytest

from core import messages

REPO = Path(__file__).resolve().parents[2]
USAGE = re.compile(r"""\bmessage\(\s*["']([a-z0-9_.]+)["']""")


def _placeholders(template: str) -> set[str]:
    return {field for _, field, _, _ in string.Formatter().parse(template) if field}


def test_every_key_used_in_the_code_is_in_the_catalog():
    used = {}
    for folder in ("core", "routers"):
        for path in (REPO / folder).rglob("*.py"):
            for key in USAGE.findall(path.read_text(encoding="utf-8")):
                used.setdefault(key, path.name)
    for name in ("main.py", "manage.py", "run.py"):
        for key in USAGE.findall((REPO / name).read_text(encoding="utf-8")):
            used.setdefault(key, name)
    missing = {key: where for key, where in used.items() if key not in messages.CATALOG}
    assert not missing, f"keys used but not defined in core/messages.py: {missing}"


def test_templates_are_english_sentences_with_simple_named_placeholders():
    for key, template in messages.CATALOG.items():
        assert re.fullmatch(r"[a-z0-9_]+(\.[a-z0-9_]+)+", key), key
        assert template.strip() == template and template, key
        for field in _placeholders(template):
            assert re.fullmatch(r"[a-z_]+", field), f"{key}: placeholder {field!r} must be a plain name"
        assert template.isascii(), f"{key}: English source strings are ASCII"


def test_a_message_carries_its_key_and_parameters_and_renders():
    msg = messages.message("exit.unknown", code=77, hex="0x0000004D")
    assert msg == {"key": "exit.unknown", "params": {"code": 77, "hex": "0x0000004D"}}
    assert messages.render(msg) == messages.CATALOG["exit.unknown"].format(code=77, hex="0x0000004D")


def test_a_stored_message_round_trips_through_json():
    msg = messages.message("exit.unknown", code=77, hex="0x0000004D")
    assert messages.loads(messages.dumps(msg)) == msg
    assert messages.render(messages.loads(messages.dumps(msg))) == messages.render(msg)


def test_wrong_parameters_are_a_programming_error():
    with pytest.raises(KeyError):
        messages.message("no.such.key")
    with pytest.raises(ValueError, match="hex"):
        messages.message("exit.unknown", code=77)
    with pytest.raises(ValueError, match="extra"):
        messages.message("exit.unknown", code=77, hex="0x4D", extra=1)


def test_rendering_an_unknown_stored_key_does_not_crash():
    # A database written by a newer panel can hold keys this version does not know.
    assert messages.render({"key": "future.key", "params": {"a": 1}}) == "future.key"
    assert messages.render(None) == ""
