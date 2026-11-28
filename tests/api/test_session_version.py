"""Sessions carry the account's session version: a password change ends every other session
(spec panel-auth "Changing the password from the panel", design D10)."""

from __future__ import annotations

import auth_utils
import database
from tests.helpers import ADMIN_PASSWORD


def _token(client, config_data) -> str:
    client.cookies.clear()
    response = client.post("/login", follow_redirects=False, data={
        "username": "admin", "password": ADMIN_PASSWORD})
    assert response.status_code == 303
    return response.cookies["session"]


def _status(client, token) -> int:
    client.cookies.clear()
    client.cookies.set("session", token)
    return client.get("/", follow_redirects=False).status_code


def test_a_new_session_version_ends_the_sessions_issued_before(app_client, config_data):
    first = _token(app_client, config_data)
    second = _token(app_client, config_data)
    assert _status(app_client, first) == 200 and _status(app_client, second) == 200
    user = database.get_user_by_username_sync("admin")
    database.change_user_password_sync(user["id"], user["hashed_password"])   # same hash, new version
    assert _status(app_client, first) == 302 and _status(app_client, second) == 302
    assert _status(app_client, _token(app_client, config_data)) == 200


def test_a_token_from_the_previous_format_is_not_accepted(app_client, config_data):
    # Before this change the token held only the user id: every browser logs in once more.
    user = database.get_user_by_username_sync("admin") or {"id": 1}
    _token(app_client, config_data)
    old_format = auth_utils._serializer.dumps(user["id"], salt="session")
    assert _status(app_client, old_format) == 302


def test_a_tampered_token_is_not_accepted(app_client, config_data):
    token = _token(app_client, config_data)
    assert _status(app_client, token[:-2] + ("AA" if not token.endswith("AA") else "BB")) == 302


def test_the_token_names_the_user_and_the_version():
    auth_utils.init_auth("k", 1)
    assert auth_utils.verify_session_token(auth_utils.create_session_token(5, 3)) == (5, 3)
    assert auth_utils.verify_session_token("garbage") is None
