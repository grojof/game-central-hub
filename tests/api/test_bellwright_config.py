"""The configuration form of a Bellwright server (spec bellwright-server "Bellwright settings in the
Configuration tab"): the game has no settings file, so the panel's saved copy is the only one."""

from __future__ import annotations

import json
import re

import database
from drivers.bellwright import DRIVER as BELLWRIGHT

BACKGROUND = {"HX-Request": "true"}
EXE_REL = "Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe"
VALID = {"ServerName": "My Realm", "SaveFile": "", "MaxPlayers": "", "Port": "7777", "PingPort": "27265"}


def _create(client, tmp_path):
    install = tmp_path / "bellwright"
    exe = install / EXE_REL
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    response = client.post("/servers", data={"name": "BW", "driver_name": "bellwright", "install_path": str(install)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1]), install


def _saved(sid):
    return json.loads(database.get_instance_sync(sid)["config_json"])


def _save(client, sid, **changes):
    return client.post(f"/servers/{sid}/config", data={**VALID, **changes}, headers=BACKGROUND)


def test_saved_settings_are_used_at_the_next_start(logged_in_client, tmp_path):
    # spec "Saved and used at the next start"
    sid, install = _create(logged_in_client, tmp_path)
    assert _save(logged_in_client, sid, SaveFile="Valley", MaxPlayers="12").status_code == 200
    command = BELLWRIGHT.get_start_command(str(install), _saved(sid))
    assert "-SaveFile=Valley" in command and command[1] == "Karvenia_08?listen?MaxSessionPlayers=12"


def test_an_empty_password_field_keeps_the_saved_password(logged_in_client, tmp_path):
    # spec "Join password kept when the field is empty"
    sid, _ = _create(logged_in_client, tmp_path)
    assert _save(logged_in_client, sid, ServerPassword="letmein").status_code == 200
    assert _save(logged_in_client, sid, ServerPassword="", ServerName="Renamed").status_code == 200
    assert _saved(sid)["ServerPassword"] == "letmein" and _saved(sid)["ServerName"] == "Renamed"


def test_an_empty_player_limit_is_shown_empty(logged_in_client, tmp_path):
    # spec "Empty player limit shown empty"
    sid, _ = _create(logged_in_client, tmp_path)
    assert _save(logged_in_client, sid).status_code == 200
    assert _saved(sid)["MaxPlayers"] is None
    page = logged_in_client.get(f"/servers/{sid}").text
    field = re.search(r'<input[^>]*name="MaxPlayers"[^>]*>', page).group(0)
    assert 'value=""' in field and "None" not in field
