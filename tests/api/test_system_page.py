"""The System page lists what games need from Windows (spec panel-ui "The System page shows the game
prerequisites"; design D7). The Windows folder and the registry are faked; checks run on each view."""

from __future__ import annotations

import re

import pytest
from markupsafe import escape

from core import i18n, prerequisites

GAME_FILES = ("d3dx9_43.dll", "xinput1_3.dll", "opengl32.dll", "ResampleDmo.dll", "dsound.dll")
IDS = ("vc_runtime", "directx", "app_compat", "media_foundation", "dsound")


@pytest.fixture
def system(tmp_path, monkeypatch):
    folder = tmp_path / "System32"
    folder.mkdir()
    for name in GAME_FILES:
        (folder / name).write_bytes(b"x")
    monkeypatch.setattr(prerequisites, "SYSTEM_DIR", folder)
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: "14.52.37029.0")
    return folder


def _shown(lang, key, **params):
    return str(escape(i18n.t(lang, key, **params)))


def _entry(page: str, prereq_id: str) -> str:
    match = re.search(rf'<li[^>]*data-prereq="{prereq_id}"[^>]*>.*?</li>', page, re.S)
    assert match, f"no entry for {prereq_id}"
    return match.group(0)


def test_every_prerequisite_is_listed_present(logged_in_client, system):
    # Scenario "Everything present"
    page = logged_in_client.get("/system").text
    assert _shown("en", "system.prereq.title") in page
    for prereq_id in IDS:
        entry = _entry(page, prereq_id)
        assert 'data-state="present"' in entry
        assert _shown("en", f"system.prereq.{prereq_id}.name") in entry
        assert _shown("en", "system.prereq.state.present") in entry, "state as text, not only colour"
        assert _shown("en", f"system.prereq.{prereq_id}.advice") not in entry


def test_dsound_missing_says_who_needs_it_and_what_to_do(logged_in_client, system):
    # Scenario "dsound.dll missing"
    (system / "dsound.dll").unlink()
    entry = _entry(logged_in_client.get("/system").text, "dsound")
    assert 'data-state="missing"' in entry
    assert _shown("en", "system.prereq.state.missing") in entry
    assert _shown("en", "system.prereq.needed_by", games="Bellwright, RuneScape: Dragonwilds, Windrose") in entry
    assert _shown("en", "system.prereq.dsound.impact") in entry
    assert _shown("en", "system.prereq.dsound.advice") in entry


def test_outdated_visual_cpp_shows_both_versions(logged_in_client, system, monkeypatch):
    # Scenario "Old Visual C++ runtime"
    monkeypatch.setattr(prerequisites, "vc_reader", lambda: "14.44.35211.0")
    entry = _entry(logged_in_client.get("/system").text, "vc_runtime")
    assert 'data-state="outdated"' in entry
    assert _shown("en", "system.prereq.outdated", installed="14.44.35211.0", required="14.52.37029.0") in entry
    assert _shown("en", "system.prereq.vc_runtime.advice") in entry


def test_a_fix_made_by_hand_shows_on_the_next_view(logged_in_client, system):
    # Scenario "Fixed without reinstalling"
    (system / "dsound.dll").unlink()
    assert 'data-state="missing"' in _entry(logged_in_client.get("/system").text, "dsound")
    (system / "dsound.dll").write_bytes(b"x")
    assert 'data-state="present"' in _entry(logged_in_client.get("/system").text, "dsound")


@pytest.mark.parametrize("lang", ["en", "es"])
def test_names_states_and_advice_in_both_languages(logged_in_client, system, lang):
    # Scenario "Both languages"
    (system / "dsound.dll").unlink()
    logged_in_client.cookies.set("lang", lang)
    page = logged_in_client.get("/system").text
    assert _shown(lang, "system.prereq.title") in page
    for prereq_id in IDS:
        assert _shown(lang, f"system.prereq.{prereq_id}.name") in _entry(page, prereq_id)
    dsound = _entry(page, "dsound")
    for key in ("system.prereq.state.missing", "system.prereq.dsound.impact", "system.prereq.dsound.advice"):
        assert _shown(lang, key) in dsound


def test_a_page_without_the_manifest_still_opens(logged_in_client, system, monkeypatch):
    # An installation copied by hand without prerequisites.json: the rest of the page works.
    def missing(*args, **kwargs):
        raise FileNotFoundError("prerequisites.json")
    monkeypatch.setattr(prerequisites, "load_manifest", missing)
    response = logged_in_client.get("/system")
    assert response.status_code == 200 and "data-prereq=" not in response.text
