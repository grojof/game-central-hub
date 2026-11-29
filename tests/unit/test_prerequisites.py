"""Live checks of the game prerequisites (spec panel-ui "The System page shows the game
prerequisites"; design D7). The Windows folder and the registry are faked."""

from __future__ import annotations

import json
import socket
import subprocess

import pytest

from core import prerequisites


def _manifest(vc_min="14.52.37029.0"):
    return {"schema": 1, "downloads": [], "game_prerequisites": [
        {"id": "vc_runtime", "check": {"vc_runtime_min": vc_min}, "provided_by": "vc_redist"},
        {"id": "directx", "check": {"system_files": ["d3dx9_43.dll", "xinput1_3.dll"]}, "provided_by": "directx"},
        {"id": "dsound", "check": {"system_files": ["dsound.dll"]}, "provided_by": "windows"},
    ]}


@pytest.fixture
def system(tmp_path, monkeypatch):
    folder = tmp_path / "System32"
    folder.mkdir()
    monkeypatch.setattr(prerequisites, "SYSTEM_DIR", folder)
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: "14.52.37029.0")
    return folder


def _by_id(results):
    return {result.id: result for result in results}


def test_present_when_the_files_exist(system):
    for name in ("d3dx9_43.dll", "xinput1_3.dll", "dsound.dll"):
        (system / name).write_bytes(b"x")
    results = _by_id(prerequisites.check_all(_manifest()))
    assert [r.state for r in results.values()] == ["present", "present", "present"]


def test_missing_lists_the_missing_files(system):
    (system / "d3dx9_43.dll").write_bytes(b"x")
    results = _by_id(prerequisites.check_all(_manifest()))
    assert results["directx"].state == "missing"
    assert results["directx"].missing_files == ("xinput1_3.dll",)
    assert results["dsound"].state == "missing"


@pytest.mark.parametrize("installed, state", [
    (None, "missing"), ("14.44.35211.0", "outdated"), ("14.52.37029.0", "present"), ("14.60.1.0", "present")])
def test_visual_cpp_by_version(system, monkeypatch, installed, state):
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: installed)
    result = _by_id(prerequisites.check_all(_manifest()))["vc_runtime"]
    assert result.state == state
    assert result.installed == installed and result.required == "14.52.37029.0"


def test_versions_compare_as_numbers_not_text(system, monkeypatch):
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: "14.100.1.0")
    assert _by_id(prerequisites.check_all(_manifest()))["vc_runtime"].state == "present"


def test_a_file_added_later_is_seen_on_the_next_check(system):
    # Scenario "Fixed without reinstalling"
    assert _by_id(prerequisites.check_all(_manifest()))["dsound"].state == "missing"
    (system / "dsound.dll").write_bytes(b"x")
    assert _by_id(prerequisites.check_all(_manifest()))["dsound"].state == "present"


def test_the_manifest_is_read_from_the_application_folder(tmp_path):
    (tmp_path / "prerequisites.json").write_text(json.dumps(_manifest()), encoding="ascii")
    assert prerequisites.load_manifest(tmp_path)["game_prerequisites"][0]["id"] == "vc_runtime"
    assert prerequisites.load_manifest()["schema"] == 1          # the repository's own manifest


def test_checks_use_no_network_and_no_subprocess(system, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a prerequisite check must not use the network or start a process")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    prerequisites.check_all(_manifest())


def test_the_real_registry_reader_returns_a_version_or_none():
    version = prerequisites.read_vc_runtime_version()
    assert version is None or all(part.isdigit() for part in version.split("."))
