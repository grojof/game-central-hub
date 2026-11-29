"""An expired session in a real browser takes the whole page to the login page and the login
returns there (spec panel-ui "Expired session during the status refresh", "Expired session during
an action", "Back to the same page"; design D8)."""

from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import expect

import database

from tests.browser.conftest import ADMIN_PASSWORD


def _log_in(page):
    page.fill("input[name=username]", "admin")
    page.fill("input[name=password]", ADMIN_PASSWORD)
    page.click("button[type=submit]")


def test_expired_session_during_the_status_refresh(page, panel, monkeypatch):
    # Scenario: Session ends while connected (live-updates), and the whole page goes to the login
    sid = panel.create_mock_server("Live")
    page.goto("/")
    expect(page.locator(f"#dash-status-{sid} [data-state]")).to_be_visible()
    monkeypatch.setattr(database, "_db_path", str(Path(panel.config["paths"]["data"]) / "hub.db"))
    admin = database.get_user_by_username_sync("admin")
    database.change_user_password_sync(admin["id"], admin["hashed_password"])   # every session ends
    # The stream re-checks the session at its next keep-alive (15 s) and the page goes to the login.
    page.wait_for_url(re.compile(r"/login(\?.*)?$"), timeout=25_000)
    expect(page.locator("input[name=username]")).to_be_visible()      # a whole login page
    expect(page.locator(f"#dash-status-{sid}")).to_have_count(0)      # not inside a badge
    _log_in(page)
    page.wait_for_url(f"{panel.url}/")


def test_expired_session_during_an_action_and_back_to_the_same_page(page, panel):
    sid = panel.create_mock_server("Not Started")
    page.goto(f"/servers/{sid}")
    expect(page.locator("#btn-start")).to_be_enabled()
    page.context.clear_cookies()
    page.click("#btn-start")
    page.wait_for_url(re.compile(r"/login\?next="))
    assert panel.http.get(f"/servers/{sid}/controls").text.count('data-state="stopped"') == 1   # not started
    _log_in(page)
    page.wait_for_url(f"{panel.url}/servers/{sid}")
    expect(page.locator("#btn-start")).to_be_visible()
