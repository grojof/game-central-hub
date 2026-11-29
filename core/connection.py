"""How players reach the game servers on this machine (spec server-connection, design D7)."""

from __future__ import annotations

import ipaddress
import re
import socket
import ssl
import urllib.request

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


# ── Public address (spec server-connection "Public address setting", "... detected only on request")

_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def public_address(value: str) -> str | None:
    """The public address to store: an IP address (IPv6 compressed) or a host name such as a DDNS
    name (RFC 1123: labels of letters, digits and inner hyphens, at most 63 characters each and 253
    in all, not all-digit at the end), lower-cased. Empty means none. Raises ValueError otherwise."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        pass
    name = value.lower().removesuffix(".")          # a fully qualified name may end with a dot
    labels = name.split(".")
    if (len(name) > 253 or len(labels) < 2 or not all(_LABEL.match(label) for label in labels)
            or labels[-1].isdigit()):
        raise ValueError(value)
    return name


TRACE_URL = "https://1.1.1.1/cdn-cgi/trace"
DETECT_TIMEOUT = 5.0
_TRACE_LIMIT = 4096


def fetch_trace(timeout: float) -> str:
    """The one outgoing request of the panel, made only when the operator presses Detect: HTTPS
    with the certificate verified, a short timeout and a bounded read."""
    context = ssl.create_default_context()
    with urllib.request.urlopen(TRACE_URL, timeout=timeout, context=context) as response:  # noqa: S310 (fixed https URL)
        return response.read(_TRACE_LIMIT).decode("ascii", errors="replace")


# Addresses that cannot be the router's address on the internet: private networks, the providers'
# shared space (CGNAT, RFC 6598) and IPv6 unique local addresses.
_INSIDE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
                                             "fc00::/7")]


def _reachable_from_internet(ip) -> bool:
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return False
    return not any(ip.version == net.version and ip in net for net in _INSIDE)


class DetectError(Exception):
    """The public address could not be found out; ``str()`` says why."""


def detect_public_address() -> str:
    """Ask the detection service once for this network's public IP address."""
    try:
        text = fetch_trace(DETECT_TIMEOUT)
    except (OSError, ValueError) as exc:          # URLError, timeouts and TLS errors are OSErrors
        raise DetectError(str(getattr(exc, "reason", None) or exc)) from exc
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "ip":
            try:
                ip = ipaddress.ip_address(value.strip())
            except ValueError:
                break
            if not _reachable_from_internet(ip):
                raise DetectError(f"the service answered a non-public address ({ip})")
            return str(ip)
    raise DetectError("the service's answer has no IP address")
