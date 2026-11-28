"""Exit codes become plain-language reasons (spec server-lifecycle "Crashes are captured", design D9)."""

from __future__ import annotations

import pytest

from core import exit_codes, messages


@pytest.mark.parametrize("code", [-1, 4294967295, 0xFFFFFFFF])
def test_minus_one_is_the_game_reporting_its_own_error(code):
    # Scenario: Game exits with -1 (4294967295), the Enshrouded case
    reason = exit_codes.reason(code)
    assert reason["key"] == "exit.game_error"
    text = messages.render(reason)
    assert "configuration" in text and "last lines" in text


def test_a_missing_dll_says_what_to_install():
    # Scenario: Game cannot load a DLL
    text = messages.render(exit_codes.reason(0xC0000135))
    assert "DLL" in text and "Visual C++ Redistributable" in text


@pytest.mark.parametrize("code, key", [
    (0xC0000005, "exit.access_violation"),
    (-1073741819, "exit.access_violation"),      # the same code as a signed 32-bit value
    (0xC0000142, "exit.dll_init_failed"),
    (0xC000007B, "exit.bad_image"),
    (0xC0000409, "exit.stack_buffer_overrun"),
    (0xC00000FD, "exit.stack_overflow"),
    (0xC000013A, "exit.console_closed"),
    (1, "exit.generic_error"),
])
def test_known_codes(code, key):
    assert exit_codes.reason(code)["key"] == key


def test_an_unknown_code_is_shown_in_decimal_and_hexadecimal():
    # Scenario: Unknown exit code
    reason = exit_codes.reason(77)
    assert reason == {"key": "exit.unknown", "params": {"code": 77, "hex": "0x0000004D"}}
    text = messages.render(reason)
    assert "77" in text and "0x0000004D" in text


def test_a_negative_unknown_code_is_shown_unsigned():
    reason = exit_codes.reason(-2)
    assert reason["params"] == {"code": 4294967294, "hex": "0xFFFFFFFE"}


def test_normalise_is_unsigned_32_bit():
    assert exit_codes.normalise(-1) == 0xFFFFFFFF
    assert exit_codes.normalise(0xC0000135) == 0xC0000135
    assert exit_codes.normalise(0) == 0
