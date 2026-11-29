"""The Windows Firewall rules the panel keeps for each game server (spec game-firewall; design D1, D2
of change game-firewall-and-repair).

Each server gets at most one inbound allow rule per protocol, named after the panel and the server
id, that lets in only the game's executable on the ports its driver declares. Rules are replaced on
every start (delete, then add), so they always match the current configuration, and removed when
the server is deleted. Nothing else in the panel runs ``netsh``: every command goes through
``RUNNER``, which tests replace.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

logger = logging.getLogger(__name__)

PROTOCOLS = ("UDP", "TCP")
_NETSH = ["netsh", "advfirewall", "firewall"]
_TIMEOUT_S = 15


def _run(args: list[str]) -> int:
    """Run one netsh command (list arguments, no shell, no window); return its exit code."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.run(args, capture_output=True, timeout=_TIMEOUT_S, creationflags=flags).returncode


RUNNER: Callable[[list[str]], int] = _run

# (protocol, sorted unique port numbers) per protocol present, UDP first.
PortGroups = tuple[tuple[str, tuple[int, ...]], ...]


@dataclass(frozen=True)
class FirewallResult:
    ok: bool
    ports: PortGroups = ()
    detail: str = ""


def managed(cfg: dict) -> bool:
    """Whether the panel manages the firewall (config ``app.manage_firewall``, on unless turned off)."""
    return bool((cfg.get("app") or {}).get("manage_firewall", True))


def rule_name(server_id: int, protocol: str) -> str:
    return f"Game Central Hub - server {int(server_id)} ({protocol})"


def group_ports(ports: Iterable) -> PortGroups:
    """Ports (objects with ``protocol`` and ``number``) grouped by protocol, without duplicates."""
    numbers: dict[str, set[int]] = {}
    for port in ports:
        protocol = str(port.protocol).upper()
        if protocol in PROTOCOLS and 1 <= int(port.number) <= 65535:
            numbers.setdefault(protocol, set()).add(int(port.number))
    return tuple((protocol, tuple(sorted(numbers[protocol]))) for protocol in PROTOCOLS if protocol in numbers)


def ports_text(groups: PortGroups) -> str:
    """'UDP 7777, 27015; TCP 27015': the ports to open by hand, for the operator."""
    return "; ".join(f"{protocol} {', '.join(str(n) for n in numbers)}" for protocol, numbers in groups)


def resolve_program(command: str, install_path: str) -> Path | None:
    """The executable a start command launches, as an existing absolute file, or None.

    Tried in order: the path as given (absolute), relative to the install folder (the launch
    working directory), then the PATH.
    """
    if not command:
        return None
    candidate = Path(command)
    if candidate.is_absolute():
        return candidate.resolve() if candidate.is_file() else None
    inside = Path(install_path) / candidate
    if inside.is_file():
        return inside.resolve()
    found = shutil.which(command)
    return Path(found).resolve() if found and Path(found).is_file() else None


def _delete(server_id: int) -> None:
    for protocol in PROTOCOLS:
        # Exit code 1 means "no rule matches" as well as a real failure; the add or show that
        # follows tells which (design D1).
        RUNNER(_NETSH + ["delete", "rule", f"name={rule_name(server_id, protocol)}"])


def ensure(server_id: int, program: Path | None, ports: Iterable) -> FirewallResult:
    """Make the server's rules let in exactly ``ports`` for ``program`` (spec "Rules follow the
    server's current configuration"). Never raises: a failure is returned with the ports."""
    groups = group_ports(ports)
    try:
        _delete(server_id)
        if not groups:
            return FirewallResult(True)
        if program is None:
            return FirewallResult(False, groups, "the game's executable was not found")
        for protocol, numbers in groups:
            code = RUNNER(_NETSH + [
                "add", "rule", f"name={rule_name(server_id, protocol)}", "dir=in", "action=allow",
                "enable=yes", "profile=any", f"program={program}", f"protocol={protocol}",
                "localport=" + ",".join(str(n) for n in numbers)])
            if code != 0:
                return FirewallResult(False, groups, f"netsh ended with code {code}")
    except Exception as exc:   # a firewall problem never stops a start (spec)
        logger.warning("Firewall rules of server %s not set: %r", server_id, exc)
        return FirewallResult(False, groups, str(exc) or type(exc).__name__)
    return FirewallResult(True, groups)


def remove(server_id: int) -> bool:
    """Delete the server's rules; True when none of them exists any more."""
    try:
        _delete(server_id)
        return all(RUNNER(_NETSH + ["show", "rule", f"name={rule_name(server_id, protocol)}"]) != 0
                   for protocol in PROTOCOLS)
    except Exception as exc:
        logger.warning("Firewall rules of server %s not removed: %r", server_id, exc)
        return False
