"""New passwords follow the same rules everywhere (spec panel-auth "New passwords follow the same
rules everywhere", design D11)."""

from __future__ import annotations

import pytest

from auth_utils import check_new_password, hash_password

CURRENT = hash_password("the-current-one")
DEFAULT = "admin"


@pytest.mark.parametrize("new, again, key", [
    ("short1", "short1", "password.too_short"),
    ("admin", "admin", "password.too_short"),          # also the default, but too short first
    ("the-current-one", "the-current-one", "password.same_as_current"),
    ("a-good-password", "a-good-passwor", "password.mismatch"),
])
def test_a_weak_or_repeated_new_password_is_refused(new, again, key):
    # Scenario: Weak or repeated new password
    problem = check_new_password(new, again, current_hash=CURRENT, default_password=DEFAULT)
    assert problem and problem["key"] == key


def test_the_default_password_cannot_be_kept():
    problem = check_new_password("changeme1", "changeme1", current_hash=CURRENT, default_password="changeme1")
    assert problem["key"] == "password.same_as_default"


def test_a_good_password_passes():
    assert check_new_password("a-good-password", "a-good-password", current_hash=CURRENT,
                              default_password=DEFAULT) is None


def test_without_a_current_password_only_the_other_rules_apply():
    assert check_new_password("a-good-password", "a-good-password", current_hash=None, default_password=DEFAULT) is None


def test_length_counts_characters_not_bytes():
    assert check_new_password("ñandúñandú"[:8], "ñandúñandú"[:8], current_hash=None, default_password=DEFAULT) is None
