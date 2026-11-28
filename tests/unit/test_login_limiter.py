"""Failed logins are limited per username and address, and per address (spec panel-auth "Failed
logins lock the username for that address", "Failed logins lock a noisy address"; design D12).
A fake clock moves time; nothing sleeps."""

from __future__ import annotations

import pytest

from auth_utils import LoginLimiter

WINDOW = 15 * 60


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def limiter(clock):
    return LoginLimiter(clock=clock)


def _fail(limiter, address="10.0.0.5", username="admin", times=1):
    for _ in range(times):
        limiter.failed(address, username)


def test_five_failures_lock_the_username_for_that_address(limiter):
    # Scenario: Sixth wrong attempt
    _fail(limiter, times=4)
    assert limiter.locked("10.0.0.5", "admin") is None
    _fail(limiter)
    wait = limiter.locked("10.0.0.5", "admin")
    assert wait is not None and 0 < wait <= WINDOW


def test_usernames_are_compared_without_case(limiter):
    _fail(limiter, username="Admin", times=5)
    assert limiter.locked("10.0.0.5", "admin") is not None


def test_another_address_is_not_affected(limiter):
    # Scenario: Other address unaffected
    _fail(limiter, times=5)
    assert limiter.locked("10.0.0.9", "admin") is None


def test_the_lock_ends_after_fifteen_minutes(limiter, clock):
    # Scenario: Lock ends
    _fail(limiter, times=5)
    clock.now += WINDOW - 1
    assert limiter.locked("10.0.0.5", "admin") is not None
    clock.now += 1
    assert limiter.locked("10.0.0.5", "admin") is None


def test_failures_older_than_the_window_do_not_count(limiter, clock):
    _fail(limiter, times=4)
    clock.now += WINDOW + 1
    _fail(limiter)
    assert limiter.locked("10.0.0.5", "admin") is None


def test_a_success_clears_the_count(limiter):
    # Scenario: Success clears the count
    _fail(limiter, times=4)
    limiter.succeeded("10.0.0.5", "admin")
    _fail(limiter, times=4)
    assert limiter.locked("10.0.0.5", "admin") is None


def test_many_usernames_from_one_address_lock_the_address(limiter):
    # Scenario: Many usernames from one address
    for i in range(20):
        _fail(limiter, username=f"user{i}")
    assert limiter.locked("10.0.0.5", "someone-else") is None
    _fail(limiter, username="user20")                  # the 21st failure
    assert limiter.locked("10.0.0.5", "someone-else") is not None
    assert limiter.locked("10.0.0.6", "someone-else") is None


def test_the_memory_used_is_bounded(clock):
    limiter = LoginLimiter(clock=clock, max_keys=100)
    for i in range(1000):
        limiter.failed(f"10.0.{i // 250}.{i % 250}", f"user{i}")
    assert limiter.tracked() <= 2 * 100


def test_a_lock_reports_what_triggered_it(limiter):
    _fail(limiter, times=4)
    assert limiter.failed("10.0.0.5", "admin") == "username"
    for i in range(20):
        limiter.failed("10.0.0.7", f"u{i}")
    assert limiter.failed("10.0.0.7", "u-last") == "address"
