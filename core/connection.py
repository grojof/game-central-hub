"""How players reach the game servers on this machine (spec server-connection, design D7)."""

from __future__ import annotations

import ipaddress
import socket

import psutil

_ANY = {"", "0.0.0.0", "::", None}


def local_addresses(host: str | None = None) -> list[str]:
    """IPv4 addresses players on the local network can use: of interfaces that are up, without
    loopback (127/8) and link-local (169.254/16). When the panel is bound to one LAN address
    (``app.host``), only that one; a panel bound to loopback says nothing about where the games
    listen, so then the machine's addresses are listed."""
    if host not in _ANY:
        try:
            bound = ipaddress.ip_address(host)
        except ValueError:
            bound = None
        if bound is not None and not (bound.is_loopback or bound.is_link_local or bound.is_unspecified):
            return [str(bound)]
    stats = psutil.net_if_stats()
    found: set[str] = set()
    for name, addresses in psutil.net_if_addrs().items():
        if name in stats and not stats[name].isup:
            continue
        for entry in addresses:
            if entry.family != socket.AF_INET:
                continue
            try:
                address = ipaddress.IPv4Address(entry.address)
            except ValueError:
                continue
            if address.is_loopback or address.is_link_local or address.is_unspecified:
                continue
            found.add(str(address))
    ordered = sorted(found, key=lambda a: ipaddress.IPv4Address(a))
    primary = _default_route_address()
    if primary in found:   # the address the machine really uses first; virtual adapters after it
        ordered.remove(primary)
        ordered.insert(0, primary)
    return ordered


def _default_route_address() -> str | None:
    """The local address of the default route. A UDP connect only selects the route: no packet is
    sent (192.0.2.1 is TEST-NET-1, reserved for documentation)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
    except OSError:
        return None


def with_port(address: str, port: int) -> str:
    """Exactly what players type: ``address:port`` (IPv6 in brackets), no scheme, no spaces."""
    try:
        if ipaddress.ip_address(address).version == 6:
            return f"[{address}]:{port}"
    except ValueError:
        pass
    return f"{address}:{port}"


def view(connection, local: list[str], public: str | None) -> dict:
    """What the "How to connect" block shows for a driver's ``Connection``: each address joined
    with the port players use (the game port, else the first one), the invite code, and the
    ports to forward."""
    join = next((p for p in connection.ports if p.purpose == "game"),
                connection.ports[0] if connection.ports else None)
    return {
        "known": connection.known,
        "invite_code": connection.invite_code,
        "ports": list(connection.ports),
        "ports_text": ", ".join(f"{p.protocol} {p.number}" for p in connection.ports),
        "local": [with_port(address, join.number) for address in local] if join else [],
        "primary": local[0] if local else None,
        "public": with_port(public, join.number) if join and public else None,
        "public_set": bool(public),
        "join_port": join.number if join else None,
    }
