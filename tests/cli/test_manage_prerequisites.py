"""``manage.py prerequisites``: the game prerequisites report the installer prints at the end
(spec panel-installer "Game DLLs are checked, never copied"; design D6, D7). It uses the panel's own
checks, so the summary and the System page cannot disagree. The Windows folder and the registry
are faked."""

from __future__ import annotations

import sys

import pytest

from core import i18n, prerequisites

GAME_FILES = ("d3dx9_43.dll", "xinput1_3.dll", "opengl32.dll", "ResampleDmo.dll", "dsound.dll")


@pytest.fixture
def system(tmp_path, monkeypatch):
    folder = tmp_path / "System32"
    folder.mkdir()
    for name in GAME_FILES:
        (folder / name).write_bytes(b"x")
    monkeypatch.setattr(prerequisites, "SYSTEM_DIR", folder)
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: "14.52.37029.0")
    return folder


@pytest.fixture
def run_prerequisites(config_file, monkeypatch, capsys):
    import manage

    def _run():
        monkeypatch.setattr(sys, "argv", ["manage.py", "prerequisites"])
        code = manage.main()
        return code, capsys.readouterr().out.splitlines()

    return _run


def test_everything_present(run_prerequisites, system):
    # Scenario "Everything present"
    code, lines = run_prerequisites()
    assert code == 0
    assert len(lines) == 5 and all(line.startswith("[ok] ") for line in lines)
    assert any(i18n.t("en", "system.prereq.dsound.name") in line for line in lines)


def test_dsound_missing_names_windrose_and_what_to_do(run_prerequisites, system):
    # Scenario "dsound.dll missing on Server Core"
    (system / "dsound.dll").unlink()
    code, lines = run_prerequisites()
    assert code == 0, "a missing prerequisite is reported, it does not fail the installer"
    line = next(line for line in lines if i18n.t("en", "system.prereq.dsound.name") in line)
    assert line.startswith("[missing] ")
    assert "Windrose" in line
    assert i18n.t("en", "system.prereq.dsound.impact") in line
    assert i18n.t("en", "system.prereq.dsound.advice") in line


def test_outdated_visual_cpp_shows_both_versions(run_prerequisites, system, monkeypatch):
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: "14.44.35211.0")
    _, lines = run_prerequisites()
    line = next(line for line in lines if i18n.t("en", "system.prereq.vc_runtime.name") in line)
    assert line.startswith("[outdated] ") and "14.44.35211.0" in line and "14.52.37029.0" in line
    assert "Enshrouded" in line and "Windrose" in line


def test_the_report_is_ascii(run_prerequisites, system):
    (system / "dsound.dll").unlink()
    _, lines = run_prerequisites()
    assert all(line.isascii() for line in lines), "it crosses PowerShell remoting pipes"
