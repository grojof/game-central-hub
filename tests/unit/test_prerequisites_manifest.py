"""The prerequisites manifest pins every third-party file (spec prerequisites-cache "One manifest
pins every third-party file", scenario "Manifest entries are complete"; design D1)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

MANIFEST = Path(__file__).resolve().parents[2] / "prerequisites.json"
ALLOWED_HOSTS = {"www.python.org", "files.pythonhosted.org", "download.visualstudio.microsoft.com",
                 "download.microsoft.com", "github.com"}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SAFE_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")       # one path segment, no separators, no ..
CHECKS = {"system_files", "vc_runtime_min"}


@pytest.fixture(scope="module")
def manifest():
    raw = MANIFEST.read_bytes()
    assert raw.isascii(), "prerequisites.json must stay ASCII (PowerShell 5.1 reads it)"
    return json.loads(raw)


def test_schema_version(manifest):
    assert manifest["schema"] == 1


def test_every_download_is_pinned_to_an_official_https_address(manifest):
    downloads = manifest["downloads"]
    assert downloads
    for entry in downloads:
        url = urlsplit(entry["url"])
        assert url.scheme == "https", entry["id"]
        assert url.hostname in ALLOWED_HOSTS, (entry["id"], url.hostname)
        assert SHA256.match(entry["sha256"]), entry["id"]
        assert entry["version"] and entry["name"], entry["id"]
        for part in (entry["id"], entry["version"], entry["file"]):
            assert SAFE_PART.match(part) and ".." not in part, (entry["id"], part)
        assert url.path.rsplit("/", 1)[-1] == entry["file"], entry["id"]


def test_ids_are_unique(manifest):
    ids = [entry["id"] for entry in manifest["downloads"]]
    game_ids = [entry["id"] for entry in manifest["game_prerequisites"]]
    assert len(ids) == len(set(ids)) and len(game_ids) == len(set(game_ids))


def test_the_installer_needs_are_all_listed(manifest):
    assert {"python", "pip", "vc_redist", "directx", "winsw"} <= {e["id"] for e in manifest["downloads"]}


def test_every_game_prerequisite_has_a_known_check_and_source(manifest):
    downloads = {entry["id"] for entry in manifest["downloads"]}
    for entry in manifest["game_prerequisites"]:
        assert SAFE_PART.match(entry["id"]), entry["id"]
        check = entry["check"]
        assert len(check) == 1 and set(check) <= CHECKS, entry["id"]
        if "system_files" in check:
            assert check["system_files"], entry["id"]
            for name in check["system_files"]:
                assert SAFE_PART.match(name) and name.lower().endswith(".dll"), (entry["id"], name)
        else:
            assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", check["vc_runtime_min"]), entry["id"]
        source = entry["provided_by"]
        assert source in downloads or source == "windows" or source.startswith("windows:"), entry["id"]


def test_the_visual_cpp_minimum_is_the_pinned_download(manifest):
    pinned = next(e for e in manifest["downloads"] if e["id"] == "vc_redist")["version"]
    vc = next(e for e in manifest["game_prerequisites"] if "vc_runtime_min" in e["check"])
    assert vc["check"]["vc_runtime_min"] == pinned
