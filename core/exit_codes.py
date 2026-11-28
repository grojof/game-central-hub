"""Why a game process ended, from its exit code (design D9).

Windows exit codes are unsigned 32-bit values; Python reports some of them as negative numbers
(``-1`` is ``0xFFFFFFFF``), so every code is normalised first. Reasons are message keys from
``core.messages``.
"""

from __future__ import annotations

from core.messages import Message, message

KNOWN: dict[int, str] = {
    0xC0000005: "exit.access_violation",
    0xC0000135: "exit.dll_not_found",
    0xC0000142: "exit.dll_init_failed",
    0xC000007B: "exit.bad_image",
    0xC0000409: "exit.stack_buffer_overrun",
    0xC00000FD: "exit.stack_overflow",
    0xC000013A: "exit.console_closed",
    0xFFFFFFFF: "exit.game_error",
    1: "exit.generic_error",
}


def normalise(code: int) -> int:
    """The exit code as Windows reports it (unsigned 32-bit)."""
    return code & 0xFFFFFFFF


def reason(code: int) -> Message:
    """The plain-language reason for a game that ended on its own with ``code``."""
    unsigned = normalise(code)
    key = KNOWN.get(unsigned)
    if key:
        return message(key)
    return message("exit.unknown", code=unsigned, hex=f"0x{unsigned:08X}")
