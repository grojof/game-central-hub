"""Checking for a newer version (spec panel-updates "The panel checks for a newer version",
"A newer version is announced"; change panel-updates D3, task 3.2)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from core import messages, updates
from tests.fakes.fake_github import LATEST, release_json


@pytest.fixture
def cfg(tmp_path):
    return {"paths": {"data": str(tmp_path / "data")}, "app": {}}


def test_a_check_stores_the_latest_release(cfg, fake_github):
    fake_github.serve_release(release_json("1.3.0"))
    record = updates.check(cfg)
    assert record["release"]["version"] == "1.3.0" and record["error"] is None and record["checked_at"]
    stored = json.loads((updates.check_file(cfg)).read_text(encoding="utf-8"))
    assert stored == record
    assert updates.stored(cfg) == record


def test_the_request_is_the_fixed_url_with_generic_headers(cfg, fake_github):
    fake_github.serve_release(release_json("1.3.0"))
    updates.check(cfg)
    (url, headers), = fake_github.requests
    assert url == LATEST
    assert headers == {"Accept": "application/vnd.github+json", "User-Agent": "game-central-hub"}


def test_github_not_reachable_is_stored_as_a_failure_without_a_release(cfg, fake_github):
    # Scenario: GitHub not reachable
    fake_github.error = OSError("getaddrinfo failed")
    record = updates.check(cfg)
    assert record["release"] is None
    assert record["error"]["key"] == "update.check_failed"
    assert "getaddrinfo failed" in messages.render(record["error"])


def test_an_answer_that_is_not_json_is_a_failure(cfg, fake_github):
    fake_github.routes[LATEST] = (b"<html>rate limited</html>", LATEST)
    assert updates.check(cfg)["error"]["key"] == "update.check_failed"


def test_a_release_without_a_package_is_reported(cfg, fake_github):
    fake_github.serve_release(release_json("1.3.0", asset=False))
    record = updates.check(cfg)
    assert record["release"] is None and record["error"]["key"] == "update.no_package"


def test_a_later_check_replaces_the_previous_result(cfg, fake_github):
    fake_github.serve_release(release_json("1.3.0"))
    updates.check(cfg)
    fake_github.serve_release(release_json("1.4.0"))
    assert updates.check(cfg)["release"]["version"] == "1.4.0"
    assert updates.stored(cfg)["release"]["version"] == "1.4.0"


def test_due_when_never_checked_or_after_a_day(cfg, fake_github):
    fake_github.serve_release(release_json("1.3.0"))
    now = datetime(2026, 12, 1, 10, 0)
    assert updates.check_if_due(now, cfg) is True
    assert len(fake_github.requests) == 1
    assert updates.check_if_due(now + timedelta(hours=23), cfg) is False
    assert len(fake_github.requests) == 1
    assert updates.check_if_due(now + timedelta(hours=24, minutes=1), cfg) is True
    assert len(fake_github.requests) == 2


def test_daily_check_off_makes_no_request(cfg, fake_github):
    # Scenario: Daily check off
    cfg["app"]["check_updates"] = False
    assert updates.check_if_due(datetime(2026, 12, 1, 10, 0), cfg) is False
    assert fake_github.requests == []


def test_a_damaged_result_file_counts_as_never_checked(cfg, fake_github):
    path = updates.check_file(cfg)
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    assert updates.stored(cfg) is None
    fake_github.serve_release(release_json("1.3.0"))
    assert updates.check_if_due(datetime(2026, 12, 1, 10, 0), cfg) is True
