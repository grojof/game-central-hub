import time

import pytest

from tests.helpers import wait_until


def test_wait_until_returns_the_value_as_soon_as_the_condition_holds():
    calls = {"n": 0}

    def condition():
        calls["n"] += 1
        return "ready" if calls["n"] >= 3 else None

    started = time.monotonic()
    assert wait_until(condition, timeout=5.0, interval=0.01) == "ready"
    assert calls["n"] == 3
    assert time.monotonic() - started < 1.0  # far below the 5 s timeout


def test_wait_until_raises_after_the_timeout_when_the_condition_never_holds():
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="the server to start"):
        wait_until(lambda: False, timeout=0.2, interval=0.05, message="the server to start")
    elapsed = time.monotonic() - started
    assert 0.2 <= elapsed < 1.0


def test_wait_until_rejects_a_non_positive_timeout():
    with pytest.raises(ValueError):
        wait_until(lambda: True, timeout=0)
