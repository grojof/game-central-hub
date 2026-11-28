"""Changing the password from the settings page (spec panel-auth "Changing the password from the
panel", design D10)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from markupsafe import escape

import auth_utils
import database
from core import i18n
from tests.helpers import ADMIN_PASSWORD

BACKGROUND = {"HX-Request": "true"}
NEW = "the-new-password-2"


def _browser(client) -> TestClient:
    """Another browser on the same running panel: its own cookies (the app is already started)."""
    return TestClient(client.app)


def _login_token(client, password=ADMIN_PASSWORD) -> str:
    response = _browser(client).post("/login", data={"username": "admin", "password": password},
                                     follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.cookies["session"]


def _works(client, token) -> bool:
    other = _browser(client)
    other.cookies.set("session", token)
    return other.get("/", follow_redirects=False).status_code == 200


def test_the_settings_page_offers_the_change(logged_in_client):
    page = logged_in_client.get("/settings").text
    assert 'hx-post="/account/password"' in page and 'name="current"' in page and 'name="again"' in page


def test_change_with_the_right_current_password(logged_in_client):
    # Scenario: Change with the right current password (two browsers)
    other_browser = _login_token(logged_in_client)
    response = logged_in_client.post("/account/password", headers=BACKGROUND,
                                     data={"current": ADMIN_PASSWORD, "new": NEW, "again": NEW})
    assert response.status_code == 200
    assert str(escape(i18n.t("en", "password.changed"))) in response.text
    this_browser = response.cookies["session"]                 # re-issued for the new version
    assert _works(logged_in_client, this_browser)
    assert not _works(logged_in_client, other_browser)
    user = database.get_user_by_username_sync("admin")
    assert auth_utils.verify_password(NEW, user["hashed_password"])


def test_wrong_current_password(logged_in_client):
    # Scenario: Wrong current password
    before = database.get_user_by_username_sync("admin")["hashed_password"]
    response = logged_in_client.post("/account/password", headers=BACKGROUND,
                                     data={"current": "not-it-at-all", "new": NEW, "again": NEW})
    assert response.status_code == 422 and response.headers["HX-Retarget"] == "#alerts"
    assert i18n.t("en", "password.current_wrong") in response.text
    assert database.get_user_by_username_sync("admin")["hashed_password"] == before


def test_the_same_rules_apply(logged_in_client):
    response = logged_in_client.post("/account/password", headers=BACKGROUND,
                                     data={"current": ADMIN_PASSWORD, "new": ADMIN_PASSWORD, "again": ADMIN_PASSWORD})
    assert response.status_code == 422 and i18n.t("en", "password.same_as_current") in response.text
