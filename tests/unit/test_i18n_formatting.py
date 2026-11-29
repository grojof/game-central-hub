"""Dates, numbers, percentages and sizes in the reader's language (spec panel-i18n "Dates, numbers
and plurals follow the language", design D3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from core import i18n

MADRID_WINTER = timezone(timedelta(hours=1))   # a fixed zone: tests do not depend on the machine


def test_a_sqlite_timestamp_is_utc_and_shown_in_the_server_zone():
    # SQLite's CURRENT_TIMESTAMP is UTC without an offset: 20:14 UTC is 21:14 in Madrid in winter.
    assert i18n.fmt_datetime("es", "2026-11-28 20:14:30", tz=MADRID_WINTER) == "28 nov 2026, 21:14"
    assert i18n.fmt_datetime("en", "2026-11-28 20:14:30", tz=MADRID_WINTER) == "Nov 28, 2026, 9:14 PM"


def test_an_iso_timestamp_keeps_its_offset():
    assert i18n.fmt_datetime("es", "2026-11-28T21:14:30+01:00", tz=MADRID_WINTER) == "28 nov 2026, 21:14"
    assert i18n.fmt_datetime("es", datetime(2026, 11, 28, 20, 14, tzinfo=UTC), tz=MADRID_WINTER) == "28 nov 2026, 21:14"


def test_a_missing_or_unreadable_timestamp_is_shown_as_is():
    assert i18n.fmt_datetime("es", None) == ""
    assert i18n.fmt_datetime("es", "ahora") == "ahora"


def test_the_server_zone_is_used_by_default():
    naive_utc = datetime(2026, 11, 28, 20, 14)
    expected = naive_utc.replace(tzinfo=UTC).astimezone()
    assert i18n.fmt_datetime("en", naive_utc.strftime("%Y-%m-%d %H:%M:%S")).startswith(f"Nov {expected.day}, 2026")


@pytest.mark.parametrize("lang, size, text", [
    ("es", 1536 * 1024, "1,5 MB"),        # Scenario: Date and size in Spanish
    ("en", 1536 * 1024, "1.5 MB"),
    ("es", 512, "512 B"),
    ("es", 3 * 1024 ** 3, "3,0 GB"),
    ("en", 1234 * 1024 ** 4, "1,234.0 TB"),
    ("en", 0, "0 B"),
])
def test_sizes(lang, size, text):
    assert i18n.fmt_size(lang, size) == text


@pytest.mark.parametrize("lang, number, text", [("es", 12345.5, "12.345,5"), ("en", 12345.5, "12,345.5")])
def test_numbers(lang, number, text):
    assert i18n.fmt_number(lang, number) == text


@pytest.mark.parametrize("lang, value, text", [("es", 0.42, "42\xa0%"), ("en", 0.42, "42%")])
def test_percentages(lang, value, text):
    assert i18n.fmt_percent(lang, value) == text
