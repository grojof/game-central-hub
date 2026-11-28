"""Characterization tests for the drivers' config file I/O and restore hooks (design D4).

Synthetic data reproducing real cases seen in production (a save copy from another host with a
foreign bind IP, half-written *.new files). Never real user saves.
"""

from __future__ import annotations

import configparser
import json
from pathlib import Path

import pytest

from drivers.conan_exiles_enhanced import DRIVER as CONAN
from drivers.enshrouded import DRIVER as ENSHROUDED
from drivers.windrose import DRIVER as WINDROSE


# ============================== Enshrouded ==============================================

def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")


@pytest.fixture
def ensh(tmp_path) -> Path:
    install = tmp_path / "enshrouded"
    install.mkdir()
    _write_json(install / "enshrouded_server.json", {
        "name": "Old Name", "saveDirectory": "./savegame", "logDirectory": "./logs", "ip": "0.0.0.0",
        "queryPort": 15637, "slotCount": 4, "tags": ["coop"], "gameSettingsPreset": "Custom",
        "gameSettings": {"playerHealthFactor": 1.5},
        "userGroups": [{"name": "Admin", "password": "adminpw", "canKickBan": True, "reservedSlots": 0}],
        "bannedAccounts": [],
    })
    return install


def _ensh_json(install: Path) -> dict:
    return json.loads((install / "enshrouded_server.json").read_text(encoding="utf-8"))


def test_enshrouded_read_maps_the_json_to_form_fields(ensh):
    values = ENSHROUDED.read_config_file(str(ensh))
    assert values["ServerName"] == "Old Name"
    assert values["QueryPort"] == 15637
    assert values["AdminPassword"] == "adminpw"


def test_enshrouded_write_keeps_keys_it_does_not_manage(ensh):
    ENSHROUDED.write_config_file(str(ensh), {"ServerName": "New Name", "SlotCount": 8})
    data = _ensh_json(ensh)
    assert data["name"] == "New Name" and data["slotCount"] == 8
    assert data["gameSettings"] == {"playerHealthFactor": 1.5}
    assert data["tags"] == ["coop"]


@pytest.mark.parametrize(("requested", "stored"), [(40, 16), (0, 1), (10, 10)])
def test_enshrouded_player_limit_is_clamped_to_1_16(ensh, requested, stored):
    ENSHROUDED.write_config_file(str(ensh), {"SlotCount": requested})
    assert _ensh_json(ensh)["slotCount"] == stored


def test_enshrouded_groups_are_only_touched_when_a_password_is_typed(ensh):
    ENSHROUDED.write_config_file(str(ensh), {"AdminPassword": "", "FriendPassword": "", "GuestPassword": ""})
    assert [g["name"] for g in _ensh_json(ensh)["userGroups"]] == ["Admin"]
    assert _ensh_json(ensh)["userGroups"][0]["password"] == "adminpw"

    ENSHROUDED.write_config_file(str(ensh), {"FriendPassword": "friendpw"})
    groups = {g["name"]: g for g in _ensh_json(ensh)["userGroups"]}
    assert groups["Friend"]["password"] == "friendpw"
    assert groups["Admin"]["password"] == "adminpw"


def test_enshrouded_refuses_to_overwrite_a_corrupt_json(ensh):
    broken = '{"name": "x",,}'
    (ensh / "enshrouded_server.json").write_text(broken, encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        ENSHROUDED.write_config_file(str(ensh), {"ServerName": "y"})
    assert excinfo.value.message["key"] == "game.config.unreadable"
    assert (ensh / "enshrouded_server.json").read_text(encoding="utf-8") == broken


def test_enshrouded_post_restore_resets_a_foreign_bind_ip(ensh):
    data = _ensh_json(ensh)
    data["ip"] = "203.0.113.45"  # a hosting provider's address, not this machine's
    data["queryPort"] = 17000
    _write_json(ensh / "enshrouded_server.json", data)
    note = ENSHROUDED.post_restore(str(ensh))
    assert _ensh_json(ensh)["ip"] == "0.0.0.0"
    assert note == {"key": "game.restore.bind_ip_reset", "params": {"ip": "203.0.113.45", "port": 17000}}


def test_enshrouded_post_restore_keeps_an_any_address_bind(ensh):
    assert ENSHROUDED.post_restore(str(ensh)) is None
    assert _ensh_json(ensh)["ip"] == "0.0.0.0"


def test_enshrouded_pre_restore_moves_the_save_aside_only_when_the_backup_has_one(ensh):
    save = ensh / "savegame"
    save.mkdir()
    (save / "3ad85aea").write_bytes(b"live")

    note = ENSHROUDED.pre_restore(str(ensh), [ensh.resolve() / "enshrouded_server.json"])
    assert note is None and (save / "3ad85aea").exists()  # config-only restore keeps the live world

    note = ENSHROUDED.pre_restore(str(ensh), [ensh.resolve() / "savegame" / "3ad85aea"])
    assert note and not save.exists()
    assert len(list(ensh.glob("savegame.pre-restore-*"))) == 1


@pytest.mark.parametrize("save_dir", [".", "./", "C:/Windows", "../outside"])
def test_enshrouded_unsafe_save_directory_falls_back_to_savegame(ensh, save_dir):
    data = _ensh_json(ensh)
    data["saveDirectory"] = save_dir
    _write_json(ensh / "enshrouded_server.json", data)
    assert ENSHROUDED._save_dir_rel(str(ensh)) == "savegame"


@pytest.mark.parametrize(("member", "expected"), [
    ("3ad85aea", "savegame/3ad85aea"),
    ("savegame_backup/3ad85aea-1", "savegame/3ad85aea-1"),
    ("3ad85aea_info-index", "savegame/3ad85aea_info-index"),
    ("3ad85aea-2.new", None),               # half-written file
    ("enshrouded_server.exe", None),
    ("logs/3ad85aea", None),
])
def test_enshrouded_restore_fallback_places_only_world_save_files(ensh, member, expected):
    assert ENSHROUDED.restore_fallback_path(str(ensh), member) == expected


def test_enshrouded_reports_its_query_port(ensh):
    assert ENSHROUDED.get_ports(str(ensh)) == ["UDP 15637"]


# ============================== Windrose ================================================

def test_windrose_reads_and_writes_inside_the_persistent_wrapper(tmp_path):
    install = tmp_path / "windrose"
    _write_json(install / "R5" / "ServerDescription.json", {
        "Version": 3,
        "ServerDescription_Persistent": {"ServerName": "Old", "PersistentServerId": "abc", "InviteCode": "XYZ"},
    })
    assert WINDROSE.read_config_file(str(install))["ServerName"] == "Old"

    WINDROSE.write_config_file(str(install), {"ServerName": "New", "InviteCode": "", "MaxPlayerCount": 6})
    data = json.loads((install / "R5" / "ServerDescription.json").read_text(encoding="utf-8"))
    persistent = data["ServerDescription_Persistent"]
    assert data["Version"] == 3
    assert persistent["ServerName"] == "New" and persistent["MaxPlayerCount"] == 6
    assert persistent["PersistentServerId"] == "abc"
    assert persistent["InviteCode"] == "XYZ"  # empty form value keeps the existing code


def test_windrose_read_of_a_missing_or_corrupt_file_is_empty(tmp_path):
    install = tmp_path / "windrose"
    assert WINDROSE.read_config_file(str(install)) == {}
    (install / "R5").mkdir(parents=True)
    (install / "R5" / "ServerDescription.json").write_text("{bad", encoding="utf-8")
    assert WINDROSE.read_config_file(str(install)) == {}


# ============================== Conan Exiles ============================================

def test_conan_round_trips_its_three_ini_files(tmp_path):
    install = tmp_path / "conan"
    values = {"ServerName": "Conan Test", "MaxPlayers": 20, "Port": 7777, "QueryPort": 27015,
              "AdminPassword": "adm", "PVPEnabled": True, "MaxNudity": "1",
              "PlayerXPRateMultiplier": 2, "ServerPassword": ""}
    CONAN.write_config_file(str(install), values)
    read = CONAN.read_config_file(str(install))
    assert read["ServerName"] == "Conan Test"
    assert read["MaxPlayers"] == "20" and read["Port"] == "7777"
    assert read["PVPEnabled"] == "True"
    assert read["PlayerXPRateMultiplier"] == "2"
    assert "ServerPassword" not in read  # empty values are not written


def test_conan_writes_keys_in_lowercase_today(tmp_path):
    # Current behaviour (configparser's default optionxform). Unreal reads INI keys
    # case-insensitively, so it works; documented here so changing it is a conscious decision.
    install = tmp_path / "conan"
    CONAN.write_config_file(str(install), {"ServerName": "X"})
    engine = (install / "ConanSandbox" / "Saved" / "Config" / "WindowsServer" / "Engine.ini").read_text(encoding="utf-8")
    assert "servername = X" in engine


def test_conan_keeps_unrelated_ini_content(tmp_path):
    install = tmp_path / "conan"
    cfg_dir = install / "ConanSandbox" / "Saved" / "Config" / "WindowsServer"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "Engine.ini").write_text("[Core.Log]\nLogNet=Warning\n", encoding="utf-8")
    CONAN.write_config_file(str(install), {"ServerName": "X"})
    cp = configparser.ConfigParser(strict=False)
    cp.read(cfg_dir / "Engine.ini", encoding="utf-8")
    assert cp.get("Core.Log", "LogNet") == "Warning"
