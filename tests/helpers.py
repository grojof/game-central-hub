"""Shared test helpers."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def wait_until(
    condition: Callable[[], T],
    timeout: float = 5.0,
    interval: float = 0.02,
    message: str = "condition",
) -> T:
    """Poll ``condition`` until it returns a truthy value and return that value.

    Use this instead of fixed sleeps: it returns as soon as the condition holds and only waits the
    full ``timeout`` when it never does, in which case it raises ``TimeoutError``.
    """
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    deadline = time.monotonic() + timeout
    while True:
        value = condition()
        if value:
            return value
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Timed out after {timeout:.2f}s waiting for {message}")
        time.sleep(min(interval, remaining))


# The admin password the API tests log in with. The panel creates the admin with the configured
# default password and then requires a new one (spec panel-auth "The default password must be
# replaced before use"), so fixtures set this one first, as deploy.bat does with manage.py secure.
ADMIN_PASSWORD = "test-admin-real-password"


def secure_admin(username: str = "admin", password: str = ADMIN_PASSWORD) -> None:
    """Give the admin a real password (clears the mandatory-change flag), like manage.py secure."""
    import database
    from auth_utils import hash_password

    user = database.get_user_by_username_sync(username)
    database.change_user_password_sync(user["id"], hash_password(password))
