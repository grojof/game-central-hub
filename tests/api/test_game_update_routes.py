"""The game update status on the server page and the dashboard (spec game-updates "A pending game
update is shown"; change game-updates-and-disk D3, task 3.2)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from markupsafe import escape

import database
from core import game_updates, i18n, jobs, messages

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"


def _shown(lang, key, **params) -> str:
    return str(escape(i18n.t(lang, key, **params)))


@pytest.fixture
def ensh(tmp_path):
    """An installed Enshrouded server whose manifest records build 26331994."""
    folder = tmp_path / "Ensh"
    (folder / "steamapps").mkdir(parents=True)
    shutil.copyfile(FIXTURES / "appmanifest_1963720.acf", folder / "steamapps" / "appmanifest_2278520.acf")
    return database.create_instance_sync("Ensh", "enshrouded", str(folder))


def _store(sid, latest=None, error=None, at="2026-12-01T05:00:00+01:00"):
    database.update_instance_settings_sync(sid, game_build_latest=latest, game_checked_at=at,
                                           game_check_error=messages.dumps(error) if error else None)


def _status(html: str) -> str:
    match = re.search(r'<div id="game-update".*?</div>', html, re.S)
    assert match, "the game update status is on the server page"
    return match.group(0)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_pending_update_is_shown_on_the_server_page_and_the_dashboard(logged_in_client, ensh, lang):
    # Scenario: Notice on the dashboard and the server page
    _store(ensh, latest=26430253)
    logged_in_client.cookies.set("lang", lang)
    status = _status(logged_in_client.get(f"/servers/{ensh}").text)
    assert _shown(lang, "server.game_update.pending", installed="26331994", latest="26430253") in status
    dashboard = logged_in_client.get("/").text
    assert 'data-game-update="1"' in dashboard
    assert _shown(lang, "server.game_update.pending", installed="26331994", latest="26430253") in dashboard


@pytest.mark.parametrize("lang", ["en", "es"])
def test_up_to_date_with_the_time_of_the_check(logged_in_client, ensh, lang):
    _store(ensh, latest=26331994)
    logged_in_client.cookies.set("lang", lang)
    status = _status(logged_in_client.get(f"/servers/{ensh}").text)
    assert _shown(lang, "server.game_update.up_to_date") in status
    assert str(escape(i18n.fmt_datetime(lang, "2026-12-01T05:00:00+01:00"))) in status
    assert 'data-game-update="1"' not in logged_in_client.get("/").text


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_failed_check_is_shown_with_its_reason(logged_in_client, ensh, lang):
    error = messages.message("game.check_failed", reason="SteamCMD exited with code 5: FAILED (No Connection)")
    _store(ensh, latest=26430253, error=error)
    logged_in_client.cookies.set("lang", lang)
    status = _status(logged_in_client.get(f"/servers/{ensh}").text)
    assert "FAILED (No Connection)" in status
    assert 'data-game-update="1"' not in logged_in_client.get("/").text, "a failed check is not an update"


def test_not_checked_yet(logged_in_client, ensh):
    status = _status(logged_in_client.get(f"/servers/{ensh}").text)
    assert _shown("en", "server.game_update.never") in status


def test_a_generic_server_has_no_game_update_status(logged_in_client, tmp_path):
    (tmp_path / "Gen").mkdir()
    sid = database.create_instance_sync("Gen", "generic", str(tmp_path / "Gen"))
    assert 'id="game-update"' not in logged_in_client.get(f"/servers/{sid}").text


def test_check_now_runs_the_check_and_answers_the_status(logged_in_client, ensh, monkeypatch):
    def fake_check(inst, cfg, driver, now=None):
        database.update_instance_settings_sync(inst["id"], game_build_latest=26430253,
                                               game_checked_at="2026-12-01T09:00:00+01:00", game_check_error=None)

    monkeypatch.setattr(game_updates, "check", fake_check)
    response = logged_in_client.post(f"/servers/{ensh}/game-update/check")
    assert response.status_code == 200
    assert _shown("en", "server.game_update.pending", installed="26331994", latest="26430253") in _status(response.text)


def test_check_now_is_refused_while_a_job_runs(logged_in_client, ensh, monkeypatch):
    monkeypatch.setattr(game_updates, "check", lambda *a, **k: pytest.fail("must not run SteamCMD"))
    jobs.create_job(ensh, "update")
    response = logged_in_client.post(f"/servers/{ensh}/game-update/check", headers={"HX-Request": "true"})
    assert response.status_code == 409
    assert _shown("en", "server.game_update.busy") in response.text


def test_after_an_update_to_that_build_the_notice_is_gone(logged_in_client, ensh, tmp_path):
    # Scenario: Updated by hand (the update job leaves the new build in the manifest)
    _store(ensh, latest=26430253)
    assert 'data-game-update="1"' in logged_in_client.get("/").text
    manifest = tmp_path / "Ensh" / "steamapps" / "appmanifest_2278520.acf"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("26331994", "26430253"), encoding="utf-8")
    assert 'data-game-update="1"' not in logged_in_client.get("/").text
    assert _shown("en", "server.game_update.up_to_date") in _status(logged_in_client.get(f"/servers/{ensh}").text)
