"""While the default password is in use, the panel asks for a new one before anything else
(spec panel-auth "The default password must be replaced before use", "New passwords follow the
same rules everywhere"; design D11)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import database
from core import i18n
from tests.helpers import ADMIN_PASSWORD, secure_admin

NEW = "a-brand-new-password"


@pytest.fixture
def fresh(config_file, config_data, guard_real_paths):
    """A new installation: the admin still has the configured default password."""
    import main

    with TestClient(main.app) as client:
        yield client, config_data["app"]["default_admin_password"]


def _login(client, password, **extra):
    return client.post("/login", data={"username": "admin", "password": password, **extra}, follow_redirects=False)


def test_first_login_with_the_default_password_leads_to_the_change_page(fresh):
    # Scenario: First login with the default password
    client, default = fresh
    assert _login(client, default).headers["location"] == "/account/password"
    for path in ("/", "/servers/1", "/settings", "/system"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/account/password", path
    page = client.get("/account/password")
    assert page.status_code == 200 and i18n.t("en", "account.password.forced") in page.text


def test_actions_are_blocked_until_the_password_is_changed(fresh, tmp_path):
    # Scenario: Actions blocked until the password is changed
    client, default = fresh
    sid = database.create_instance_sync("G", "generic", str(tmp_path))
    _login(client, default)
    response = client.post(f"/servers/{sid}/start", headers={"HX-Request": "true"}, follow_redirects=False)
    assert response.status_code == 403 and response.headers["HX-Redirect"] == "/account/password"
    assert client.post(f"/servers/{sid}/start", follow_redirects=False).headers["location"] == "/account/password"


def test_logout_and_the_language_stay_reachable(fresh):
    client, default = fresh
    _login(client, default)
    assert client.post("/language", data={"lang": "es", "next": "/"}, follow_redirects=False).status_code == 303
    assert client.get("/static/js/panel.js").status_code == 200
    assert client.post("/logout", follow_redirects=False).headers["location"] == "/login"


def test_replacing_the_password_unlocks_the_panel(fresh):
    # Scenario: Password replaced
    client, default = fresh
    _login(client, default)
    response = client.post("/account/password", data={"new": NEW, "again": NEW}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    assert client.get("/", follow_redirects=False).status_code == 200      # this browser stays in
    client.cookies.clear()
    assert _login(client, default).status_code == 401
    assert _login(client, NEW).headers["location"] == "/"


@pytest.mark.parametrize("new, again, key", [
    ("short", "short", "password.too_short"),
    (NEW, NEW + "x", "password.mismatch"),
])
def test_a_weak_new_password_is_refused_and_the_old_one_still_works(fresh, new, again, key):
    # Scenario: Weak or repeated new password (mandatory change)
    client, default = fresh
    _login(client, default)
    response = client.post("/account/password", data={"new": new, "again": again})
    assert response.status_code == 422
    expected = i18n.render("en", {"key": key, "params": {"count": 8}} if key == "password.too_short"
                           else {"key": key, "params": {}})
    assert expected in response.text
    client.cookies.clear()
    assert _login(client, default).headers["location"] == "/account/password"


def test_the_default_password_cannot_be_chosen_again(fresh):
    client, default = fresh
    _login(client, default)
    response = client.post("/account/password", data={"new": default, "again": default})
    assert response.status_code == 422 and i18n.t("en", "password.same_as_default") in response.text


def test_a_password_set_with_manage_py_is_not_asked_again(fresh):
    # Scenario: Password already set with manage.py
    client, _ = fresh
    secure_admin()
    assert _login(client, ADMIN_PASSWORD).headers["location"] == "/"


def test_an_existing_installation_still_on_the_default_password_is_asked_too(fresh):
    # A database from before this change has no flag set; the login itself notices the default.
    client, default = fresh
    user = database.get_user_by_username_sync("admin")
    database.set_must_change_password_sync(user["id"], False)
    assert _login(client, default).headers["location"] == "/account/password"


def test_the_change_page_needs_a_session(app_client):
    assert app_client.get("/account/password", follow_redirects=False).status_code == 302
