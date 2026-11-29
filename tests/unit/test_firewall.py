"""The firewall rules the panel keeps for each game server (spec game-firewall; design D1, D2).
`netsh` never runs here: the `firewall_calls` fixture records the commands and answers exit codes."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import firewall
from drivers.base import Port

UDP_PORTS = (Port("UDP", 27015, "query"), Port("UDP", 7777, "game"))


def _adds(calls):
    return [args for args in calls.commands if args[3] == "add"]


def test_rule_names_identify_the_panel_and_the_server():
    assert firewall.rule_name(3, "UDP") == "Game Central Hub - server 3 (UDP)"
    assert firewall.rule_name(3, "TCP") == "Game Central Hub - server 3 (TCP)"


def test_one_rule_for_the_game_executable_on_its_ports(firewall_calls, tmp_path):
    # Scenario "Game with two UDP ports"
    exe = tmp_path / "Conan Server" / "ConanSandboxServer-Win64-Shipping.exe"
    result = firewall.ensure(5, exe, UDP_PORTS)
    assert result.ok
    assert _adds(firewall_calls) == [[
        "netsh", "advfirewall", "firewall", "add", "rule", "name=Game Central Hub - server 5 (UDP)",
        "dir=in", "action=allow", "enable=yes", "profile=any", f"program={exe}", "protocol=UDP",
        "localport=7777,27015"]]


def test_one_rule_per_protocol_without_duplicates(firewall_calls, tmp_path):
    # Scenario "Ports of two protocols"
    ports = (Port("TCP", 27015, "query"), Port("UDP", 7777, "game"), Port("UDP", 7777, "voice"))
    firewall.ensure(2, tmp_path / "server.exe", ports)
    adds = _adds(firewall_calls)
    assert [a[5] for a in adds] == ["name=Game Central Hub - server 2 (UDP)", "name=Game Central Hub - server 2 (TCP)"]
    assert [a[-1] for a in adds] == ["localport=7777", "localport=27015"]


def test_rules_are_replaced_on_every_ensure(firewall_calls, tmp_path):
    # Scenarios "Port changed between two starts", "Rule removed by hand"
    firewall.ensure(1, tmp_path / "server.exe", (Port("UDP", 15637, "query"),))
    firewall.ensure(1, tmp_path / "server.exe", (Port("UDP", 17061, "query"),))
    verbs = [(args[3], args[5]) for args in firewall_calls.commands]
    assert verbs == [
        ("delete", "name=Game Central Hub - server 1 (UDP)"), ("delete", "name=Game Central Hub - server 1 (TCP)"),
        ("add", "name=Game Central Hub - server 1 (UDP)"),
        ("delete", "name=Game Central Hub - server 1 (UDP)"), ("delete", "name=Game Central Hub - server 1 (TCP)"),
        ("add", "name=Game Central Hub - server 1 (UDP)")]
    assert firewall_calls.commands[-1][-1] == "localport=17061"


def test_only_rules_named_after_the_server_are_touched(firewall_calls, tmp_path):
    # Scenario "Another program's rule"
    firewall.ensure(7, tmp_path / "server.exe", UDP_PORTS)
    firewall.remove(7)
    for args in firewall_calls.commands:
        assert args[5] in ("name=Game Central Hub - server 7 (UDP)", "name=Game Central Hub - server 7 (TCP)")


def test_a_delete_with_nothing_to_delete_is_not_a_failure(firewall_calls, tmp_path):
    firewall_calls.codes["delete"] = 1          # netsh: "No rules match the specified criteria"
    assert firewall.ensure(1, tmp_path / "server.exe", UDP_PORTS).ok


def test_a_failing_add_reports_the_ports(firewall_calls, tmp_path):
    # Scenario "Rule cannot be created"
    firewall_calls.codes["add"] = 1
    result = firewall.ensure(1, tmp_path / "server.exe", UDP_PORTS)
    assert not result.ok and result.ports == ((("UDP", (7777, 27015)),))
    assert "1" in result.detail


def test_an_exception_reports_the_ports(firewall_calls, tmp_path):
    def broken(args):
        raise OSError("netsh is not there")
    firewall_calls.fail_with = broken
    result = firewall.ensure(1, tmp_path / "server.exe", UDP_PORTS)
    assert not result.ok and "netsh is not there" in result.detail


def test_no_executable_means_no_rule_but_the_old_ones_go(firewall_calls):
    # Scenario "Executable not found"
    result = firewall.ensure(4, None, UDP_PORTS)
    assert not result.ok and result.ports == ((("UDP", (7777, 27015)),))
    assert _adds(firewall_calls) == []
    assert {args[3] for args in firewall_calls.commands} == {"delete"}


def test_no_ports_removes_the_rules_and_adds_none(firewall_calls, tmp_path):
    # Scenario "Game that declares no ports": nothing is opened, rules it no longer needs go
    result = firewall.ensure(6, tmp_path / "server.exe", ())
    assert result.ok and result.ports == ()
    assert _adds(firewall_calls) == []


def test_remove_checks_the_rules_are_gone(firewall_calls):
    # Scenario "Delete a server"
    assert firewall.remove(9) is True
    assert [args[3] for args in firewall_calls.commands] == ["delete", "delete", "show", "show"]


def test_remove_reports_a_rule_still_there(firewall_calls):
    # Scenario "Removal fails": `netsh` answers 1 for "no rule" and for "requires elevation" alike,
    # so the result comes from `show rule` (0 = the rule still exists).
    firewall_calls.codes["show"] = 0
    assert firewall.remove(9) is False


def test_ports_text_for_the_operator():
    assert firewall.ports_text((("UDP", (7777, 27015)), ("TCP", (27015,)))) == "UDP 7777, 27015; TCP 27015"


@pytest.mark.parametrize("given, expected", [("absolute", True), ("relative", True), ("path", True), ("missing", False)])
def test_the_program_is_resolved_to_an_existing_file(tmp_path, monkeypatch, given, expected):
    install = tmp_path / "game"
    (install / "bin").mkdir(parents=True)
    exe = install / "bin" / "server.exe"
    exe.write_bytes(b"MZ")
    on_path = tmp_path / "tools" / "java.exe"
    on_path.parent.mkdir()
    on_path.write_bytes(b"MZ")
    monkeypatch.setattr(firewall.shutil, "which", lambda name: str(on_path) if name == "java" else None)
    command = {"absolute": str(exe), "relative": "bin/server.exe", "path": "java", "missing": "nope.exe"}[given]
    resolved = firewall.resolve_program(command, str(install))
    assert (resolved is not None) is expected
    if resolved is not None:
        assert resolved.is_absolute() and resolved.is_file()


def test_the_real_runner_is_never_reached_in_tests():
    with pytest.raises(AssertionError, match="real firewall"):
        firewall.RUNNER(["netsh", "advfirewall", "firewall", "show", "rule", "name=x"])
