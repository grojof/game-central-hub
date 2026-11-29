"""Failed logins are limited and wrong usernames do not stand out (spec panel-auth "Login failures
do not reveal usernames", "Failed logins lock the username for that address", "Failed logins lock
a noisy address", "Wrong current password"; design D12)."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

import auth_utils
from core import i18n
from tests.helpers import ADMIN_PASSWORD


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


def _from(client, address):
    return TestClient(client.app, client=(address, 50000))


def _login(client, password, username="admin"):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=False)


def test_a_wrong_password_and_an_unknown_user_answer_alike(app_client, clock, monkeypatch):
    # Scenario: Wrong password and unknown user answer alike
    checks = []
    real = auth_utils.verify_password
    monkeypatch.setattr(auth_utils, "verify_password", lambda p, h: checks.append(h) or real(p, h))
    import routers.auth as auth_routes
    monkeypatch.setattr(auth_routes, "verify_password", auth_utils.verify_password)
    wrong_password = _login(app_client, "nope-nope-nope")
    unknown_user = _login(app_client, "nope-nope-nope", username="nobody")
    assert wrong_password.status_code == unknown_user.status_code == 401
    message = i18n.t("en", "login.failed")
    assert message in wrong_password.text and message in unknown_user.text
    assert len(checks) == 2, "both answers checked a password hash (no early return for unknown users)"


def test_the_sixth_attempt_is_refused_even_with_the_right_password(app_client, clock, caplog):
    # Scenario: Sixth wrong attempt
    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            assert _login(app_client, "wrong-password").status_code == 401
    response = _login(app_client, ADMIN_PASSWORD)
    assert response.status_code == 429 and "session" not in response.cookies
    assert i18n.t("en", "login.locked", count=15) in response.text
    assert any("admin" in r.getMessage() and "testclient" in r.getMessage() for r in caplog.records)


def test_another_address_still_logs_in(app_client, clock):
    # Scenario: Other address unaffected
    for _ in range(5):
        _login(app_client, "wrong-password")
    assert _login(_from(app_client, "10.0.0.9"), ADMIN_PASSWORD).status_code == 303


def test_the_lock_ends(app_client, clock):
    # Scenario: Lock ends
    for _ in range(5):
        _login(app_client, "wrong-password")
    clock.now += 15 * 60
    assert _login(app_client, ADMIN_PASSWORD).status_code == 303


def test_a_noisy_address_is_locked_for_every_username(app_client, clock, caplog):
    # Scenario: Many usernames from one address
    with caplog.at_level(logging.WARNING):
        for i in range(21):
            _login(app_client, "x-wrong-password", username=f"user{i}")
    assert _login(app_client, ADMIN_PASSWORD).status_code == 429
    assert any("address" in r.getMessage() for r in caplog.records)


def test_a_wrong_current_password_counts_as_a_failed_login(logged_in_client, clock):
    # Scenario: Wrong current password (counts as a failed login attempt)
    for _ in range(5):
        response = logged_in_client.post("/account/password", headers={"HX-Request": "true"},
                                         data={"current": "wrong", "new": "x-new-password", "again": "x-new-password"})
        assert response.status_code == 422
    other = TestClient(logged_in_client.app)
    assert _login(other, ADMIN_PASSWORD).status_code == 429
