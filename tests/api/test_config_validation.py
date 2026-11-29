"""Server configuration values are checked before anything is saved (spec panel-ui "Invalid
configuration value")."""

from __future__ import annotations

import json

import pytest
from markupsafe import escape

import database
from core import i18n

BACKGROUND = {"HX-Request": "true"}
VALID = {"ServerName": "Mine", "SlotCount": "8", "QueryPort": "15637", "Ip": "0.0.0.0",
         "GameSettingsPreset": "Default", "VoiceChatMode": "Proximity"}


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    install.mkdir()
    response = logged_in_client.post("/servers", data={"name": "Ensh", "driver_name": "enshrouded",
                                                       "install_path": str(install)}, follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1]), install


def _save(client, sid, **changes):
    return client.post(f"/servers/{sid}/config", data={**VALID, **changes}, headers=BACKGROUND)


def _label(key):
    return {"SlotCount": "Max Players", "ServerName": "Server Name", "GameSettingsPreset": "Difficulty Preset"}[key]


@pytest.mark.parametrize("changes, key, field", [
    ({"SlotCount": "many"}, "server.config.invalid_number", "SlotCount"),
    ({"ServerName": "  "}, "server.config.required", "ServerName"),
    ({"GameSettingsPreset": "Impossible"}, "server.config.invalid_choice", "GameSettingsPreset"),
])
def test_an_invalid_value_is_refused_naming_the_field_and_nothing_is_saved(logged_in_client, ensh, changes, key,
                                                                          field):
    sid, install = ensh
    assert _save(logged_in_client, sid).status_code == 200
    saved_db = database.get_instance_sync(sid)["config_json"]
    saved_file = (install / "enshrouded_server.json").read_text(encoding="utf-8")
    response = _save(logged_in_client, sid, **changes)
    assert response.status_code == 422
    assert response.headers["HX-Retarget"] == "#alerts"
    assert str(escape(i18n.t("en", key, field=_label(field)))) in response.text
    assert database.get_instance_sync(sid)["config_json"] == saved_db
    assert (install / "enshrouded_server.json").read_text(encoding="utf-8") == saved_file


def test_the_field_is_named_in_the_reader_language(logged_in_client, ensh):
    sid, _ = ensh
    logged_in_client.cookies.set("lang", "es")
    response = _save(logged_in_client, sid, SlotCount="muchos")
    assert response.status_code == 422
    assert str(escape(i18n.t("es", "server.config.invalid_number", field="Jugadores máximos"))) in response.text


def test_decimal_numbers_are_kept(logged_in_client, tmp_path):
    install = tmp_path / "conan"
    install.mkdir()
    response = logged_in_client.post("/servers", data={"name": "Conan", "driver_name": "conan_exiles_enhanced",
                                                       "install_path": str(install)}, follow_redirects=False)
    sid = int(response.headers["location"].rsplit("/", 1)[1])
    form = {"ServerName": "C", "MaxPlayers": "40", "Port": "7777", "QueryPort": "27015",
            "PlayerXPRateMultiplier": "1.5", "HarvestAmountMultiplier": "2,5", "ItemSpoilRateScale": "1",
            "DayCycleSpeedScale": "", "MaxNudity": "0", "ServerRegion": "0", "CommunityID": "0"}
    assert logged_in_client.post(f"/servers/{sid}/config", data=form, headers=BACKGROUND).status_code == 200
    config = json.loads(database.get_instance_sync(sid)["config_json"])
    assert config["PlayerXPRateMultiplier"] == 1.5 and config["HarvestAmountMultiplier"] == 2.5
    assert config["ItemSpoilRateScale"] == 1 and config["DayCycleSpeedScale"] == 1   # empty: the default
