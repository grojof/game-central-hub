"""When a server's nightly maintenance is due (spec server-maintenance "Maintenance never runs twice
or over a job"; change unattended-servers D4, task 4.1). Times are the server's local wall clock."""

from __future__ import annotations

from datetime import datetime

import pytest

from core import scheduler


def _server(time="05:00", enabled=1, last=None) -> dict:
    return {"maintenance_enabled": enabled, "maintenance_time": time, "last_maintenance_at": last}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


@pytest.mark.parametrize("now, due", [
    ("2026-11-29T04:59:59", False),      # before the slot
    ("2026-11-29T05:00:00", True),       # at the slot
    ("2026-11-29T05:20:00", True),       # Scenario: Panel back 20 minutes late
    ("2026-11-29T05:59:59", True),       # still within the hour
    ("2026-11-29T06:00:00", False),      # the window is over
    ("2026-11-29T09:00:00", False),      # Scenario: Panel back hours late
])
def test_due_within_one_hour_of_the_slot(now, due):
    assert (scheduler.due(_server(), at(now)) is not None) is due


def test_the_slot_is_returned_so_it_can_be_recorded():
    assert scheduler.due(_server(), at("2026-11-29T05:20:00")) == at("2026-11-29T05:00:00")


def test_already_run_today_is_not_due_again():
    # Scenario: Two ticks in the same minute
    server = _server(last="2026-11-29T05:00:00")
    assert scheduler.due(server, at("2026-11-29T05:00:30")) is None
    assert scheduler.due(server, at("2026-11-30T05:00:00")) == at("2026-11-30T05:00:00")   # the next day


def test_turned_off_is_never_due():
    # Scenario: Maintenance turned off
    assert scheduler.due(_server(enabled=0), at("2026-11-29T05:00:00")) is None
    assert scheduler.next_run(_server(enabled=0), at("2026-11-29T04:00:00")) is None


def test_a_slot_at_midnight():
    server = _server(time="00:00")
    assert scheduler.due(server, at("2026-11-29T23:59:00")) is None
    assert scheduler.due(server, at("2026-11-30T00:00:00")) == at("2026-11-30T00:00:00")


def test_a_late_evening_slot_missed_before_midnight_runs_just_after_it():
    server = _server(time="23:30")
    assert scheduler.due(server, at("2026-11-30T00:10:00")) == at("2026-11-29T23:30:00")
    assert scheduler.due(server, at("2026-11-30T00:40:00")) is None


def test_the_skipped_hour_of_a_dst_change_runs_at_the_next_tick():
    # Clocks go from 01:59:59 to 03:00:00: a 02:30 slot never shows on the clock.
    server = _server(time="02:30")
    assert scheduler.due(server, at("2026-03-29T01:59:59")) is None
    assert scheduler.due(server, at("2026-03-29T03:00:00")) == at("2026-03-29T02:30:00")


def test_the_repeated_hour_of_a_dst_change_does_not_run_twice():
    # Clocks go from 02:59:59 back to 02:00:00: 02:30 shows twice.
    server = _server(time="02:30")
    slot = scheduler.due(server, at("2026-10-25T02:30:00"))
    assert slot == at("2026-10-25T02:30:00")
    server["last_maintenance_at"] = slot.isoformat()
    assert scheduler.due(server, at("2026-10-25T02:30:00")) is None    # the second 02:30


@pytest.mark.parametrize("now, expected", [
    ("2026-11-29T04:00:00", "2026-11-29T05:00:00"),
    ("2026-11-29T05:10:00", "2026-11-29T05:00:00"),     # due now, not run yet
    ("2026-11-29T09:00:00", "2026-11-30T05:00:00"),
])
def test_next_run(now, expected):
    assert scheduler.next_run(_server(), at(now)) == at(expected)


def test_next_run_after_todays_run_is_tomorrow():
    assert scheduler.next_run(_server(last="2026-11-29T05:00:00"), at("2026-11-29T05:01:00")) == at("2026-11-30T05:00:00")


@pytest.mark.parametrize("text, parsed", [("05:00", (5, 0)), ("00:00", (0, 0)), ("23:59", (23, 59)), ("4:30", (4, 30))])
def test_valid_times(text, parsed):
    assert scheduler.parse_time(text) == parsed


@pytest.mark.parametrize("text", ["25:00", "24:00", "12:60", "", "noon", "5", "05:00:00", None, "-1:00"])
def test_invalid_times(text):
    assert scheduler.parse_time(text) is None


def test_a_stored_time_that_is_not_valid_is_never_due():
    assert scheduler.due(_server(time="99:99"), at("2026-11-29T05:00:00")) is None
    assert scheduler.next_run(_server(time="99:99"), at("2026-11-29T05:00:00")) is None


def test_saving_after_todays_slot_settles_it_so_nothing_runs_at_once():
    server = _server(time="08:30")
    settled = scheduler.settled(server, at("2026-11-29T09:00:00"))
    assert settled == "2026-11-29T08:30:00"
    server["last_maintenance_at"] = settled
    assert scheduler.due(server, at("2026-11-29T09:00:30")) is None
    assert scheduler.next_run(server, at("2026-11-29T09:00:30")) == at("2026-11-30T08:30:00")


def test_saving_before_todays_slot_keeps_it():
    server = _server(time="05:00", last="2026-11-28T05:00:00")
    assert scheduler.settled(server, at("2026-11-29T04:00:00")) == "2026-11-28T05:00:00"
    assert scheduler.settled(_server(time="05:00"), at("2026-11-29T04:00:00")) == "2026-11-28T05:00:00"


def test_saving_never_moves_the_last_run_back():
    server = _server(time="05:00", last="2026-11-29T05:00:00")
    assert scheduler.settled(server, at("2026-11-29T09:00:00")) == "2026-11-29T05:00:00"
