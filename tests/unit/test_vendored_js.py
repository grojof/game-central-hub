"""The vendored client library is the pinned release, byte for byte (spec panel-ui "The client
library is pinned and verified", design D7)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

STATIC_JS = Path(__file__).resolve().parents[2] / "static" / "js"
VENDOR = json.loads((STATIC_JS / "vendor.json").read_text(encoding="utf-8"))
NOTICES = (Path(__file__).resolve().parents[2] / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(VENDOR))
def test_the_vendored_file_matches_the_pinned_release(name):
    # Scenario: Vendored file changed
    entry = VENDOR[name]
    data = (STATIC_JS / entry["file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry["sha256"], (
        f"static/js/{entry['file']} is not {name} {entry['version']} as published at {entry['source']}")
    assert f"'{entry['version']}'" in data.decode("utf-8") or f'"{entry["version"]}"' in data.decode("utf-8")


@pytest.mark.parametrize("name", sorted(VENDOR))
def test_the_pin_is_a_release_and_is_in_the_notices(name):
    entry = VENDOR[name]
    assert entry["source"].startswith(f"https://github.com/bigskysoftware/{name}/releases/download/v{entry['version']}/")
    assert date.fromisoformat(entry["released"])
    assert f"{name} {entry['version']}" in NOTICES or f"[{name}](https://{name}.org) {entry['version']}" in NOTICES
