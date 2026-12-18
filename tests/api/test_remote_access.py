"""The panel behind an HTTPS proxy on the same machine (spec panel-security, change
secure-remote-access): forwarded headers trusted from 127.0.0.1 only, secure cookies over HTTPS, and
security headers on every answer."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import auth_utils
import database
from tests.helpers import ADMIN_PASSWORD

PROXY = ("127.0.0.1", 50000)          # Caddy on the same machine
NETWORK = ("10.0.0.9", 50000)         # another computer of the local network
VIA_HTTPS = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.7"}
FOUR = {"x-content-type-options": "nosniff", "referrer-policy": "same-origin", "x-frame-options": "DENY",
        "content-security-policy": "frame-ancestors 'none'"}


class Clock:
    def __init__(self):
        self.now = 5_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(auth_utils, "login_limiter", auth_utils.LoginLimiter(clock=fake))
    return fake


def _as(client, address) -> TestClient:
    return TestClient(client.app, client=address)


def _login(client, password, headers=None):
    return client.post("/login", data={"username": "admin", "password": password}, headers=headers or {},
                       follow_redirects=False)


def _set_cookies(response) -> list[str]:
    return response.headers.get_list("set-cookie")


def _cookie(response, name: str) -> str:
    return next(c for c in _set_cookies(response) if c.startswith(f"{name}="))


# -- 1. Trusting only a local proxy (D1) -------------------------------------------------------------

def test_behind_the_proxy_the_forwarded_client_is_locked_not_the_proxy(app_client, clock):
    # Scenario "Login attempts behind the proxy"
    proxy = _as(app_client, PROXY)
    for _ in range(5):
        assert _login(proxy, "wrong-password", {"X-Forwarded-For": "203.0.113.7"}).status_code == 401
    assert _login(proxy, ADMIN_PASSWORD, {"X-Forwarded-For": "203.0.113.7"}).status_code == 429
    assert _login(proxy, ADMIN_PASSWORD, {"X-Forwarded-For": "198.51.100.2"}).status_code == 303, \
        "another client behind the same proxy still logs in"


def test_forwarded_headers_from_the_network_are_ignored(app_client, clock):
    # Scenario "A forged header from the network"
    network = _as(app_client, NETWORK)
    for _ in range(5):
        assert _login(network, "wrong-password", {"X-Forwarded-For": "203.0.113.7"}).status_code == 401
    assert _login(network, ADMIN_PASSWORD).status_code == 429, "the computer's own address was locked"
    response = _login(_as(app_client, PROXY), ADMIN_PASSWORD, {"X-Forwarded-For": "203.0.113.7"})
    assert response.status_code == 303, "the forged address was never counted"
    forged = _login(_as(app_client, ("10.0.0.10", 50000)), ADMIN_PASSWORD, VIA_HTTPS)
    assert "secure" not in _cookie(forged, "session").lower()
    assert "strict-transport-security" not in forged.headers


def test_run_py_never_lets_the_environment_widen_the_trust(monkeypatch):
    # Scenario "The environment cannot widen the trust"
    import run
    import uvicorn

    calls = []
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append(kwargs))
    assert run.main(["--host", "127.0.0.1", "--port", "9999"]) == 0
    assert calls and calls[0]["proxy_headers"] is False


# -- 2. Secure cookies (D2) -----------------------------------------------------------------------------

def test_behind_the_https_proxy_the_session_cookie_is_secure(app_client, clock):
    # Scenario "Behind the local HTTPS proxy"
    response = _login(_as(app_client, PROXY), ADMIN_PASSWORD, VIA_HTTPS)
    assert response.status_code == 303
    cookie = _cookie(response, "session").lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_on_the_local_network_the_cookie_is_not_secure(app_client, clock):
    # Scenario "Local network"
    response = _login(_as(app_client, NETWORK), ADMIN_PASSWORD)
    assert response.status_code == 303
    assert "secure" not in _cookie(response, "session").lower()


@pytest.mark.parametrize(("address", "headers", "secure"), [(PROXY, VIA_HTTPS, True), (NETWORK, {}, False)])
def test_the_language_cookie_follows_the_scheme(app_client, address, headers, secure):
    response = _as(app_client, address).post("/language", data={"lang": "es", "next": "/login"}, headers=headers,
                                             follow_redirects=False)
    assert ("secure" in _cookie(response, "lang").lower()) is secure


def test_logging_out_behind_the_proxy_deletes_a_secure_cookie(app_client, clock):
    # Scenario "Logging out behind the proxy"
    proxy = _as(app_client, PROXY)
    assert _login(proxy, ADMIN_PASSWORD, VIA_HTTPS).status_code == 303
    response = proxy.post("/logout", headers=VIA_HTTPS, follow_redirects=False)
    assert "secure" in _cookie(response, "session").lower()


# -- 3. Security headers (D3) ----------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/login", "/static/js/panel.js", "/servers/999999"])
def test_every_answer_over_http_has_the_four_headers_and_no_hsts(logged_in_client, path):
    # Scenario "A page over plain HTTP": a page, a static file and an answer from the app
    response = logged_in_client.get(path, headers={"HX-Request": "true"}, follow_redirects=False)
    for name, value in FOUR.items():
        assert response.headers.get(name) == value, (path, name)
    assert "strict-transport-security" not in response.headers


def test_over_https_hsts_too(app_client):
    # Scenario "A page over HTTPS"
    response = _as(app_client, PROXY).get("/login", headers=VIA_HTTPS)
    assert response.headers["strict-transport-security"] == "max-age=31536000"
    assert response.headers["x-frame-options"] == "DENY"


def test_the_unexpected_error_page_has_the_headers(config_file, config_data, guard_real_paths, monkeypatch):
    # Scenario "Error pages too": answered outside the user middleware
    import main
    from tests.helpers import secure_admin

    with TestClient(main.app, raise_server_exceptions=False) as client:
        secure_admin()
        assert _login(client, ADMIN_PASSWORD).status_code == 303
        monkeypatch.setattr(database, "list_instances", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        response = client.get("/")
    assert response.status_code == 500
    for name, value in FOUR.items():
        assert response.headers.get(name) == value, name


def test_a_live_stream_still_streams_with_the_headers(logged_in_client, tmp_path):
    # Scenario "Live updates keep working"
    from core import runtime
    from core.runtime import State
    logged_in_client.app.state.live = {"tick": 0.05, "figures_every": 0.5, "keepalive_every": 0.3, "max_seconds": 1.0}
    install = tmp_path / "live"
    install.mkdir()
    response = logged_in_client.post("/servers", data={"name": "Live", "driver_name": "generic",
                                                       "install_path": str(install)}, follow_redirects=False)
    sid = int(response.headers["location"].rsplit("/", 1)[1])
    runtime.get_runtime(sid, initial=State.STOPPED)
    response = logged_in_client.get(f"/servers/{sid}/events")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in response.text
    assert response.headers["x-frame-options"] == "DENY"
