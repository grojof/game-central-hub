"""The machine's addresses players on the LAN can use, and how an address is joined with its port
(spec server-connection "Loopback and link-local addresses", "Copy the public address"; design D7)."""

from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest

from core import connection


def _addr(family, address):
    return SimpleNamespace(family=family, address=address, netmask=None, broadcast=None, ptp=None)


@pytest.fixture
def interfaces(monkeypatch):
    addrs = {
        "Ethernet": [_addr(socket.AF_INET, "192.168.1.20"), _addr(socket.AF_INET6, "fe80::1")],
        "Loopback Pseudo-Interface 1": [_addr(socket.AF_INET, "127.0.0.1")],
        "Wi-Fi": [_addr(socket.AF_INET, "169.254.10.3")],
        "vEthernet (down)": [_addr(socket.AF_INET, "10.0.0.5")],
        "Tailscale": [_addr(socket.AF_INET, "100.101.1.2")],
    }
    stats = {name: SimpleNamespace(isup=name != "vEthernet (down)") for name in addrs}
    monkeypatch.setattr(connection.psutil, "net_if_addrs", lambda: addrs)
    monkeypatch.setattr(connection.psutil, "net_if_stats", lambda: stats)


def test_only_usable_ipv4_addresses_of_interfaces_that_are_up(interfaces):
    # Scenario: Loopback and link-local addresses
    assert connection.local_addresses() == ["100.101.1.2", "192.168.1.20"]


@pytest.mark.parametrize("host", ["0.0.0.0", "", "::", None])
def test_listening_on_every_address_lists_them_all(interfaces, host):
    assert connection.local_addresses(host) == ["100.101.1.2", "192.168.1.20"]


def test_listening_on_one_address_lists_only_that_one(interfaces):
    assert connection.local_addresses("192.168.1.20") == ["192.168.1.20"]


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "169.254.3.4", "::1"])
def test_a_panel_bound_to_loopback_still_lists_the_lan_addresses(interfaces, host):
    # The game servers listen on the network whatever address the panel itself is bound to
    # (Scenario: Loopback and link-local addresses).
    assert connection.local_addresses(host) == ["100.101.1.2", "192.168.1.20"]


@pytest.mark.parametrize("address, port, joined", [
    ("192.168.1.20", 17061, "192.168.1.20:17061"),
    ("mygames.duckdns.org", 17061, "mygames.duckdns.org:17061"),
    ("2001:db8::7", 17061, "[2001:db8::7]:17061"),
])
def test_an_address_with_its_port_is_exactly_address_colon_port(address, port, joined):
    # Scenario: Copy the public address (no scheme, no protocol, no spaces)
    assert connection.with_port(address, port) == joined


def test_the_address_of_the_default_route_comes_first(interfaces, monkeypatch):
    # Virtual adapters (WSL, Hyper-V) are listed too, but after the one the machine really uses.
    monkeypatch.setattr(connection, "_default_route_address", lambda: "192.168.1.20")
    assert connection.local_addresses() == ["192.168.1.20", "100.101.1.2"]


def test_the_default_route_lookup_sends_nothing():
    # A UDP connect only picks the route; no packet leaves the machine (192.0.2.1 is TEST-NET-1).
    found = connection._default_route_address()
    assert found is None or connection.ipaddress.IPv4Address(found)
