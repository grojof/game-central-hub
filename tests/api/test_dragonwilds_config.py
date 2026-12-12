"""The configuration form of a RuneScape: Dragonwilds server (spec dragonwilds-server), and the
password fields a game removes from its own file (change dragonwilds-driver, design D5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from markupsafe import escape

import database
from core import i18n

BACKGROUND = {"HX-Request": "true"}
INI_REL = Path("RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini")
VALID = {"OwnerId": "0123456789abcdef0123456789abcdef", "ServerName": "Mine", "DefaultWorldName": "MyWorld",
         "PlatformPolicy": "Crossplay", "Port": "7777", "BeaconPort": "8888"}


def _create(client, tmp_path, driver: str) -> tuple[int, Path]:
    install = tmp_path / driver
    install.mkdir()
    response = client.post("/servers", data={"name": driver, "driver_name": driver, "install_path": str(install)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1]), install


def _saved(sid: int) -> dict:
    return json.loads(database.get_instance_sync(sid)["config_json"])


@pytest.fixture
def dragonwilds(logged_in_client, tmp_path):
    return _create(logged_in_client, tmp_path, "dragonwilds")


def _save(client, sid, **changes):
    return client.post(f"/servers/{sid}/config", data={**VALID, **changes}, headers=BACKGROUND)


def test_the_form_writes_the_game_file_and_the_saved_copy(logged_in_client, dragonwilds):
    sid, install = dragonwilds
    assert _save(logged_in_client, sid, AdminPassword="s3cret", Port="17777").status_code == 200
    data = (install / INI_REL).read_bytes()
    assert b"ServerName=Mine\r\n" in data and b"AdminPassword=s3cret\r\n" in data
    assert b"Port" not in data   # ports go on the command line only
    assert _saved(sid)["Port"] == 17777 and _saved(sid)["AdminPassword"] == "s3cret"


def test_a_platform_outside_the_list_is_refused(logged_in_client, dragonwilds):
    # spec "Platform outside the list"
    sid, install = dragonwilds
    response = _save(logged_in_client, sid, PlatformPolicy="Steam")
    assert response.status_code == 422
    assert str(escape(i18n.t("en", "server.config.invalid_choice", field="Platforms"))) in response.text
    assert not (install / INI_REL).exists()


def test_the_admin_password_survives_the_game_removing_it(logged_in_client, dragonwilds):
    # spec "Empty field after the game removed it"
    sid, install = dragonwilds
    assert _save(logged_in_client, sid, AdminPassword="s3cret").status_code == 200
    path = install / INI_REL
    path.write_text("".join(line for line in path.read_text(encoding="utf-8").splitlines(keepends=True)
                            if not line.startswith("AdminPassword=")), encoding="utf-8")   # what the game does
    assert _save(logged_in_client, sid, AdminPassword="", ServerName="Renamed").status_code == 200
    assert _saved(sid)["AdminPassword"] == "s3cret"
    assert "AdminPassword=s3cret" in path.read_text(encoding="utf-8")


def test_a_password_removed_by_hand_from_another_game_is_not_brought_back(logged_in_client, tmp_path):
    # spec "Other games are not affected" (Enshrouded: the file on disk wins over the saved copy)
    sid, install = _create(logged_in_client, tmp_path, "enshrouded")
    form = {"ServerName": "E", "SlotCount": "8", "QueryPort": "15637", "Ip": "0.0.0.0",
            "GameSettingsPreset": "Default", "VoiceChatMode": "Proximity"}
    url = f"/servers/{sid}/config"
    assert logged_in_client.post(url, data={**form, "AdminPassword": "adminpw"}, headers=BACKGROUND).status_code == 200
    path = install / "enshrouded_server.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["userGroups"] = [group for group in data["userGroups"] if group["name"] != "Admin"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert logged_in_client.post(url, data={**form, "AdminPassword": ""}, headers=BACKGROUND).status_code == 200
    assert _saved(sid).get("AdminPassword") == ""
    assert all(group["name"] != "Admin" for group in json.loads(path.read_text(encoding="utf-8"))["userGroups"])
