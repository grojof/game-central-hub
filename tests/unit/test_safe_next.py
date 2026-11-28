"""Return addresses stay inside the panel (spec panel-ui "Return address stays inside the panel",
design D9): used by the login, the language selector and the expired-session redirect."""

from __future__ import annotations

import pytest

from auth_utils import safe_next


@pytest.mark.parametrize("value", ["/servers/1", "/servers/1?tab=backups", "/", "/settings#security"])
def test_paths_inside_the_panel_are_kept(value):
    assert safe_next(value) == value


@pytest.mark.parametrize("value", [
    None, "", "servers/1", "//evil.example/x", "/\\evil.example", "/\\\\evil", "http://evil.example/",
    "https:/evil", "javascript:alert(1)", "/servers/1\r\nSet-Cookie: x=1", "/a\x00b", " /servers/1",
    "\\\\host\\share", "/%2F%2Fevil.example", "/%5Cevil.example",
])
def test_anything_else_becomes_the_dashboard(value):
    assert safe_next(value) == "/"


def test_the_login_and_logout_pages_are_not_return_addresses():
    # Returning to /login after logging in would loop.
    assert safe_next("/login") == "/" and safe_next("/logout") == "/"
    assert safe_next("/login?next=/servers/1") == "/"
