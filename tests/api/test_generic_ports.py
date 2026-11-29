"""A generic server declares the ports its operator enters (spec server-connection "Each game declares
how players connect": scenarios "Generic server with ports", "Unknown connection", "Invalid ports")."""

from __future__ import annotations

import json

import pytest
from markupsafe import escape

import database
from core import i18n

BACKGROUND = {"HX-Request": "true"}


@pytest.fixture
def generic(logged_in_client, tmp_path):
    install = tmp_path / "gen"
    install.mkdir()
    response = logged_in_client.post("/servers", data={"name": "Gen", "driver_name": "generic",
                                                       "install_path": str(install)}, follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _save(client, sid, ports):
    return client.post(f"/servers/{sid}/config", data={"executable": "C:/games/server.exe", "arguments": "",
                                                       "ports": ports}, headers=BACKGROUND)


def _shown(lang, key, **params):
    return str(escape(i18n.t(lang, key, **params)))


def test_ports_are_stored_normalised_and_shown_in_how_to_connect(logged_in_client, generic):
    # Scenario "Generic server with ports"
    assert _save(logged_in_client, generic, " udp 7777 ,tcp 27015").status_code == 200
    assert json.loads(database.get_instance_sync(generic)["config_json"])["ports"] == "UDP 7777, TCP 27015"
    page = logged_in_client.get(f"/servers/{generic}").text
    assert "UDP 7777, TCP 27015" in page
    assert _shown("en", "connect.unknown") not in page


def test_without_ports_the_connection_is_unknown_and_says_where_to_enter_them(logged_in_client, generic):
    # Scenario "Unknown connection"
    page = logged_in_client.get(f"/servers/{generic}").text
    assert _shown("en", "connect.unknown") in page
    assert "Ports" in i18n.t("en", "connect.unknown")


@pytest.mark.parametrize("lang, label", [("en", "Ports"), ("es", "Puertos")])
def test_invalid_ports_are_refused_naming_the_field(logged_in_client, generic, lang, label):
    # Scenario "Invalid ports"
    assert _save(logged_in_client, generic, "UDP 7777").status_code == 200
    saved = database.get_instance_sync(generic)["config_json"]
    logged_in_client.cookies.set("lang", lang)
    response = _save(logged_in_client, generic, "UDP 70000, SCTP 5")
    assert response.status_code == 422
    assert _shown(lang, "server.config.invalid_ports", field=label) in response.text
    assert database.get_instance_sync(generic)["config_json"] == saved


def test_the_field_is_in_the_configuration_form(logged_in_client, generic):
    page = logged_in_client.get(f"/servers/{generic}").text
    assert 'name="ports"' in page and 'placeholder="UDP 7777, TCP 27015"' in page
