"""The `ports` configuration field type: a list such as `UDP 7777, TCP 27015` (spec server-connection
"Each game declares how players connect"; design D6 of change game-firewall-and-repair)."""

from __future__ import annotations

import pytest

from drivers.base import Port, format_ports, parse_ports


@pytest.mark.parametrize("text, expected", [
    ("UDP 7777", (("UDP", 7777),)),
    ("udp 7777, Tcp 27015", (("UDP", 7777), ("TCP", 27015))),
    ("  UDP   7777 ,TCP 1  ,  UDP 65535 ", (("UDP", 7777), ("TCP", 1), ("UDP", 65535))),
    ("UDP 7777, UDP 7777", (("UDP", 7777),)),
    ("", ()),
    ("   ", ()),
])
def test_valid_lists(text, expected):
    assert tuple((p.protocol, p.number) for p in parse_ports(text)) == expected


@pytest.mark.parametrize("text", ["UDP 70000", "UDP 0", "SCTP 5", "7777", "UDP", "UDP 77x", "UDP 7777 TCP 1", "UDP 7777,,TCP 1"])
def test_anything_else_is_refused(text):
    with pytest.raises(ValueError):
        parse_ports(text)


def test_the_normalised_text():
    assert format_ports(parse_ports(" udp 7777 ,tcp 27015")) == "UDP 7777, TCP 27015"
    assert format_ports(()) == ""


def test_ports_are_for_players():
    assert parse_ports("UDP 7777")[0] == Port("UDP", 7777, "game")
