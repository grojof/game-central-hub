"""How players reach each game (spec server-connection "Each game declares how players connect",
design D7). The drivers read it from the server's own configuration; nothing is guessed."""

from __future__ import annotations

import json
from pathlib import Path

from drivers.base import Connection, Port
from drivers.conan_exiles_enhanced import DRIVER as CONAN
from drivers.dragonwilds import DRIVER as DRAGONWILDS
from drivers.enshrouded import DRIVER as ENSHROUDED
from drivers.generic import DRIVER as GENERIC
from drivers.windrose import DRIVER as WINDROSE


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_enshrouded_uses_the_query_port_of_its_configuration(tmp_path):
    # Scenario: Game with a configured port
    _write(tmp_path / "enshrouded_server.json", json.dumps({"queryPort": 17061}))
    assert ENSHROUDED.get_connection(str(tmp_path), {}) == Connection(ports=(Port("UDP", 17061, "query"),), known=True)
    assert ENSHROUDED.get_ports(str(tmp_path)) == ["UDP 17061"]          # what manage.py prints


def test_enshrouded_without_configuration_uses_the_game_default(tmp_path):
    assert ENSHROUDED.get_connection(str(tmp_path), {}).ports == (Port("UDP", 15637, "query"),)


def test_conan_lists_its_game_and_query_ports(tmp_path):
    _write(tmp_path / "ConanSandbox" / "Saved" / "Config" / "WindowsServer" / "Engine.ini",
           "[URL]\nPort=7790\nQueryPort=27020\n")
    connection = CONAN.get_connection(str(tmp_path), {})
    assert connection.known and connection.invite_code is None
    assert connection.ports == (Port("UDP", 7790, "game"), Port("UDP", 27020, "query"))


def test_conan_falls_back_to_the_saved_panel_values_then_the_defaults(tmp_path):
    assert CONAN.get_connection(str(tmp_path), {"Port": "7781"}).ports == (Port("UDP", 7781, "game"),
                                                                          Port("UDP", 27015, "query"))


def test_windrose_players_join_with_the_invite_code(tmp_path):
    # Scenario: Game that uses an invite code
    _write(tmp_path / "R5" / "ServerDescription.json",
           json.dumps({"ServerDescription_Persistent": {"InviteCode": "AB12CD", "ServerName": "x"}}))
    assert WINDROSE.get_connection(str(tmp_path), {}) == Connection(invite_code="AB12CD", known=True)


def test_windrose_before_its_first_start_has_no_code_yet(tmp_path):
    connection = WINDROSE.get_connection(str(tmp_path), {})
    assert connection.known and connection.invite_code is None and connection.ports == ()


def test_a_generic_server_does_not_guess(tmp_path):
    # Scenario: Unknown connection
    assert GENERIC.get_connection(str(tmp_path), {}) == Connection()
    assert GENERIC.get_ports(str(tmp_path)) == []


def test_bad_port_values_are_not_shown(tmp_path):
    _write(tmp_path / "enshrouded_server.json", json.dumps({"queryPort": "abc"}))
    assert ENSHROUDED.get_connection(str(tmp_path), {}).ports == (Port("UDP", 15637, "query"),)
    _write(tmp_path / "enshrouded_server.json", json.dumps({"queryPort": 70000}))
    assert ENSHROUDED.get_connection(str(tmp_path), {}).ports == (Port("UDP", 15637, "query"),)


def test_dragonwilds_lists_its_game_and_world_settings_ports(tmp_path):
    # spec dragonwilds-server "Default ports": both come from the panel's saved configuration
    assert DRAGONWILDS.get_connection(str(tmp_path), {}) == Connection(
        ports=(Port("UDP", 7777, "game"), Port("UDP", 8888, "beacon")), known=True)
    assert DRAGONWILDS.get_connection(str(tmp_path), {"Port": 17777, "BeaconPort": "18888"}).ports == (
        Port("UDP", 17777, "game"), Port("UDP", 18888, "beacon"))


def test_dragonwilds_invalid_ports_are_not_shown(tmp_path):
    # spec dragonwilds-server "Invalid port value"
    assert DRAGONWILDS.get_connection(str(tmp_path), {"Port": 70000, "BeaconPort": "x"}).ports == (
        Port("UDP", 7777, "game"), Port("UDP", 8888, "beacon"))
