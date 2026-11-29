"""An expired or missing session takes the whole page to the login page, and the login returns
there (spec panel-ui "An expired session takes the whole page to the login page", panel-auth
"Expired session"; design D8, D9)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from tests.helpers import ADMIN_PASSWORD


def _next_of(location: str) -> str | None:
    parts = urlsplit(location)
    assert parts.path == "/login"
    return parse_qs(parts.query).get("next", [None])[0]


def test_a_full_page_without_session_redirects_with_its_address(app_client):
    response = app_client.get("/servers/7?tab=backups", follow_redirects=False)
    assert response.status_code == 302
    assert _next_of(response.headers["location"]) == "/servers/7?tab=backups"


@pytest.mark.parametrize("method, path", [("get", "/servers/7/controls"), ("post", "/servers/7/start"),
                                          ("get", "/api/stats/7")])
def test_a_background_request_without_session_takes_the_whole_page_to_login(app_client, method, path):
    # Scenarios: Expired session during the status refresh / during an action
    response = getattr(app_client, method)(path, follow_redirects=False, headers={
        "HX-Request": "true", "HX-Current-URL": "http://testserver/servers/7"})
    assert response.status_code == 401
    assert _next_of(response.headers["HX-Redirect"]) == "/servers/7"
    assert "<html" not in response.text            # the login page is never put inside the page


def test_an_expired_session_counts_as_no_session(app_client, config_data, monkeypatch):
    # Scenario: Expired session
    import auth_utils

    token = auth_utils.create_session_token(1)
    monkeypatch.setattr(auth_utils, "_session_max_age", -1)      # every token is too old now
    app_client.cookies.set("session", token)
    response = app_client.get("/", follow_redirects=False)
    assert response.status_code == 302 and urlsplit(response.headers["location"]).path == "/login"


def test_an_outside_current_url_is_not_used_as_return_address(app_client):
    response = app_client.get("/servers/7/controls", follow_redirects=False, headers={
        "HX-Request": "true", "HX-Current-URL": "https://evil.example/phish"})
    assert response.status_code == 401
    assert _next_of(response.headers["HX-Redirect"]) in (None, "/")


def test_logging_in_returns_to_the_page(app_client, config_data):
    # Scenario: Back to the same page
    page = app_client.get("/login?next=/servers/7", follow_redirects=False)
    assert 'name="next" value="/servers/7"' in page.text
    response = app_client.post("/login", follow_redirects=False, data={
        "username": "admin", "password": ADMIN_PASSWORD, "next": "/servers/7"})
    assert response.status_code == 303 and response.headers["location"] == "/servers/7"


@pytest.mark.parametrize("unsafe", ["https://evil.example/", "//evil.example", "/" + chr(92) + "evil.example", "/login"])
def test_logging_in_never_returns_outside_the_panel(app_client, config_data, unsafe):
    # Scenario: Return address stays inside the panel
    response = app_client.post("/login", follow_redirects=False, data={
        "username": "admin", "password": ADMIN_PASSWORD, "next": unsafe})
    assert response.status_code == 303 and response.headers["location"] == "/"
