"""Characterization tests for login, logout, sessions and the logs WebSocket (design D4)."""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect
from tests.helpers import ADMIN_PASSWORD


def test_a_request_without_a_session_is_redirected_to_login(app_client):
    response = app_client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/login"


@pytest.mark.parametrize("path", ["/login", "/static/js/htmx.min.js"])
def test_login_page_and_static_files_are_public(app_client, path):
    assert app_client.get(path, follow_redirects=False).status_code == 200


def test_a_wrong_password_is_rejected_with_401_and_no_session(app_client):
    response = app_client.post("/login", data={"username": "admin", "password": "wrong"}, follow_redirects=False)
    assert response.status_code == 401
    assert "session" not in response.cookies


def test_a_correct_login_sets_a_session_cookie_that_lasts_session_expire_hours(app_client, config_data):
    response = app_client.post(
        "/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303
    cookie = response.headers["set-cookie"].lower()
    assert "session=" in cookie and "httponly" in cookie
    assert f"max-age={config_data['app']['session_expire_hours'] * 3600}" in cookie


def test_a_logged_in_user_reaches_the_dashboard(logged_in_client):
    assert logged_in_client.get("/", follow_redirects=False).status_code == 200


def test_logout_ends_the_session(logged_in_client):
    response = logged_in_client.post("/logout", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"
    logged_in_client.cookies.clear()
    assert logged_in_client.get("/", follow_redirects=False).status_code == 302


def test_a_tampered_session_cookie_is_rejected(app_client):
    app_client.cookies.set("session", "not-a-valid-signed-token")
    assert app_client.get("/", follow_redirects=False).status_code == 302


def test_the_logs_websocket_refuses_a_connection_without_a_session(app_client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with app_client.websocket_connect("/ws/logs/1") as ws:
            ws.receive_text()
    assert exc.value.code == 1008


def test_the_logs_websocket_accepts_a_logged_in_user(logged_in_client):
    with logged_in_client.websocket_connect("/ws/logs/1") as ws:
        assert ws is not None  # accepted; no buffered lines for an unknown instance
