"""The update notice on every page and the Updates card in System (spec panel-updates "The panel
shows its version", "A newer version is announced"; change panel-updates D4, task 3.3)."""

from __future__ import annotations

import re

import pytest
import yaml
from markupsafe import escape

from core import i18n, updates, version
from tests.fakes.fake_github import release_json

PAGES = ["/", "/servers/add", "/settings", "/system"]


def _shown(lang, key, **params) -> str:
    return str(escape(i18n.t(lang, key, **params)))


@pytest.fixture
def installed(monkeypatch):
    """Make the panel report a version (by default a release, 1.2.0)."""
    def set_version(number="1.2.0", release=True, stamp=None):
        monkeypatch.setattr(version, "installed", lambda *a: version.Version(number=number, release=release, stamp=stamp))
    set_version()
    return set_version


def _checked(client, fake_github, **release):
    fake_github.serve_release(release_json(**release))
    updates.check(client.app.state.config)


def _card(html: str) -> str:
    match = re.search(r'<section id="updates".*?</section>', html, re.S)
    assert match, "the Updates card is on the System page"
    return match.group(0)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_newer_version_is_announced_on_every_page(logged_in_client, installed, fake_github, lang):
    # Scenario: Newer version published
    _checked(logged_in_client, fake_github, version="1.3.0")
    logged_in_client.cookies.set("lang", lang)
    for page in PAGES:
        html = logged_in_client.get(page).text
        assert "data-update-notice" in html, page
        assert _shown(lang, "system.updates.notice", version="1.3.0") in html, page
        assert 'href="/system#updates"' in html


def test_no_notice_when_up_to_date_or_after_a_failed_check(logged_in_client, installed, fake_github):
    _checked(logged_in_client, fake_github, version="1.2.0")
    assert "data-update-notice" not in logged_in_client.get("/").text
    fake_github.error = OSError("no route")
    updates.check(logged_in_client.app.state.config)
    assert "data-update-notice" not in logged_in_client.get("/").text


def test_no_notice_on_the_login_page(app_client, installed, fake_github):
    _checked(app_client, fake_github, version="1.3.0")
    assert "data-update-notice" not in app_client.get("/login").text


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_card_shows_the_version_the_check_and_the_new_release(logged_in_client, installed, fake_github, lang):
    _checked(logged_in_client, fake_github, version="1.3.0", body="### Added\n\n- <script>alert(1)</script> fast restarts")
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.get("/system").text)
    assert "1.2.0" in card
    assert _shown(lang, "system.updates.available", version="1.3.0") in card
    assert "&lt;script&gt;alert(1)&lt;/script&gt; fast restarts" in card and "<script>alert" not in card
    assert 'hx-post="/system/update"' in card
    assert _shown(lang, "system.updates.update", version="1.3.0") in card
    stored = updates.stored(logged_in_client.app.state.config)
    assert str(escape(i18n.fmt_datetime(lang, stored["checked_at"]))) in card


def test_a_development_build_shows_its_stamp_and_is_offered_the_latest(logged_in_client, installed, fake_github):
    installed(number=None, release=False, stamp="2026-11-29 18:00 (3b13280)")
    _checked(logged_in_client, fake_github, version="1.0.0")
    card = _card(logged_in_client.get("/system").text)
    assert _shown("en", "system.updates.dev_build_stamp", stamp="2026-11-29 18:00 (3b13280)") in card
    assert _shown("en", "system.updates.available", version="1.0.0") in card


def test_never_checked(logged_in_client, installed):
    card = _card(logged_in_client.get("/system").text)
    assert _shown("en", "system.updates.never_checked") in card
    assert 'hx-post="/system/update"' not in card


def test_check_now_up_to_date(logged_in_client, installed, fake_github):
    # Scenario: Up to date
    installed("1.3.0")
    fake_github.serve_release(release_json("1.3.0"))
    response = logged_in_client.post("/system/updates/check")
    assert response.status_code == 200
    card = _card(response.text)
    assert _shown("en", "system.updates.up_to_date") in card
    assert 'hx-post="/system/update"' not in card
    assert len(fake_github.requests) == 1


@pytest.mark.parametrize("lang", ["en", "es"])
def test_check_now_failing_says_why(logged_in_client, installed, fake_github, lang):
    # Scenario: GitHub not reachable
    fake_github.error = OSError("getaddrinfo failed")
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.post("/system/updates/check").text)
    assert "getaddrinfo failed" in card
    assert 'hx-post="/system/update"' not in card


def test_the_daily_check_setting_is_saved(logged_in_client, installed, config_file):
    response = logged_in_client.post("/system/updates/settings", data={})
    assert response.status_code == 200
    assert yaml.safe_load(config_file.read_text(encoding="utf-8"))["app"]["check_updates"] is False
    assert logged_in_client.app.state.config["app"]["check_updates"] is False
    assert not re.search(r'id="check-updates"[^>]*checked', _card(response.text))
    response = logged_in_client.post("/system/updates/settings", data={"check_updates": "1"})
    assert yaml.safe_load(config_file.read_text(encoding="utf-8"))["app"]["check_updates"] is True
    assert re.search(r'id="check-updates"[^>]*checked', _card(response.text))


def test_the_routes_need_a_login(app_client):
    for path in ("/system/updates/check", "/system/updates/settings"):
        response = app_client.post(path, follow_redirects=False)
        assert response.status_code in (302, 303, 401), path


# --- Update pressed (change panel-updates D5, D7; task 4.4) -------------------------------------

def test_update_answers_the_updating_panel(logged_in_client, monkeypatch):
    from core import updates as module
    calls = []
    monkeypatch.setattr(module, "start_update", lambda cfg: calls.append(cfg) or {"status": "running", "to": "1.3.0"})
    response = logged_in_client.post("/system/update")
    assert response.status_code == 200
    assert 'data-update-progress="1"' in response.text
    assert _shown("en", "system.updates.updating", version="1.3.0") in response.text
    assert calls == [logged_in_client.app.state.config]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_refused_update_is_an_alert_in_the_readers_language(logged_in_client, monkeypatch, lang):
    from core import messages as msgs
    from core import updates as module
    from core.server_service import Refused

    def refuse(cfg):
        raise Refused(msgs.message("update.refused.job", job=7))

    monkeypatch.setattr(module, "start_update", refuse)
    logged_in_client.cookies.set("lang", lang)
    response = logged_in_client.post("/system/update", headers={"HX-Request": "true"})
    assert response.status_code == 409
    assert _shown(lang, "update.refused.job", job=7) in response.text


def test_update_needs_a_login(app_client):
    assert app_client.post("/system/update", follow_redirects=False).status_code in (302, 303, 401)


# --- The result of the last update (spec "The operator sees the update through"; task 6.1) -------

import json as _json


def _write_result(client, **fields):
    from core import updates as module
    path = module.result_file(client.app.state.config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps(fields), encoding="utf-8")


def _live_updater():
    import psutil
    me = psutil.Process()
    return {"pid": me.pid, "create_time": me.create_time(), "exe": me.exe()}


def test_the_status_route_answers_the_result(logged_in_client):
    _write_result(logged_in_client, status="running", to="1.3.0", updater=_live_updater())
    assert logged_in_client.get("/system/update/status").json() == {"status": "running", "to": "1.3.0"}
    _write_result(logged_in_client, status="succeeded", to="1.3.0", updater=_live_updater())
    assert logged_in_client.get("/system/update/status").json() == {"status": "succeeded", "to": "1.3.0"}


def test_a_running_result_whose_updater_is_gone_is_interrupted(logged_in_client):
    _write_result(logged_in_client, status="running", to="1.3.0",
                  updater={"pid": 999999, "create_time": 1.0, "exe": "C:/x/powershell.exe"})
    assert logged_in_client.get("/system/update/status").json()["status"] == "interrupted"


def test_no_update_yet(logged_in_client):
    assert logged_in_client.get("/system/update/status").json() == {"status": None, "to": None}


def test_the_status_route_needs_a_login(app_client):
    assert app_client.get("/system/update/status", follow_redirects=False).status_code in (302, 303, 401)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_system_page_shows_a_successful_update(logged_in_client, installed, lang):
    installed("1.3.0")
    _write_result(logged_in_client, status="succeeded", **{"from": "1.2.0"}, to="1.3.0",
                  finished_at="2026-12-01T10:02:00+01:00", log="C:/gamehub/logs/update-1.log", updater=None)
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.get("/system").text)
    from core import messages as msgs
    text = msgs.render(msgs.message("update.succeeded", at="2026-12-01T10:02:00+01:00", old="1.2.0", version="1.3.0"), lang)
    assert str(escape(text)) in card


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_system_page_shows_a_failed_update_with_its_reason_and_log(logged_in_client, installed, lang):
    _write_result(logged_in_client, status="failed", **{"from": "1.2.0"}, to="1.3.0",
                  finished_at="2026-12-01T10:02:00+01:00", log="C:/gamehub/logs/update-1.log",
                  reason="the installer ended with code 1: Copy-Application: access denied", updater=None)
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.get("/system").text)
    assert "Copy-Application: access denied" in card
    assert "C:/gamehub/logs/update-1.log" in card
    assert 'data-update-result="failed"' in card


def test_while_an_update_runs_there_is_no_notice_and_no_update_button(logged_in_client, installed, fake_github):
    _checked(logged_in_client, fake_github, version="1.3.0")
    _write_result(logged_in_client, status="running", **{"from": "1.2.0"}, to="1.3.0", updater=_live_updater())
    html = logged_in_client.get("/system").text
    assert "data-update-notice" not in html
    card = _card(html)
    assert 'hx-post="/system/update"' not in card
    assert 'data-update-result="running"' in card
