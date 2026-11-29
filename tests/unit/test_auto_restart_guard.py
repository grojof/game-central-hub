"""The crash loop guard and the restart texts (spec server-lifecycle "Automatic restart after a
crash"; change unattended-servers D2, task 3.1)."""

from __future__ import annotations

from core import messages, server_service


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_defaults_are_10_seconds_and_3_crashes_in_10_minutes():
    assert server_service.RESTART_DELAY_S == 10
    assert server_service.CRASH_LIMIT == 3 and server_service.CRASH_WINDOW_S == 600


def test_three_crashes_within_10_minutes_reach_the_limit():
    clock = Clock()
    guard = server_service.CrashGuard(clock)
    assert guard.record(1) == 1
    clock.now += 200
    assert guard.record(1) == 2
    clock.now += 200
    assert guard.record(1) == 3


def test_crashes_older_than_10_minutes_are_forgotten():
    clock = Clock()
    guard = server_service.CrashGuard(clock)
    guard.record(1)
    guard.record(1)
    clock.now += 601
    assert guard.record(1) == 1


def test_each_server_is_counted_on_its_own():
    guard = server_service.CrashGuard(Clock())
    guard.record(1)
    guard.record(1)
    assert guard.record(2) == 1


def test_the_restart_note_shows_the_crash_reason_and_the_time_in_the_readers_language():
    reason = messages.message("exit.ended_while_panel_down")
    note = messages.message("restart.done", at="2026-11-29T05:00:12+00:00", reason=reason)
    for lang in ("en", "es"):
        text = messages.render(note, lang)
        assert messages.render(reason, lang) in text
        assert "2026" in text and "{" not in text
    gave_up = messages.render(messages.message("restart.gave_up", count=3, reason=reason), "es")
    assert "3" in gave_up and messages.render(reason, "es") in gave_up
    after = messages.render(messages.message("restart.after_panel", at="2026-11-29T05:00:12+00:00"), "en")
    assert "panel" in after and "2026" in after
