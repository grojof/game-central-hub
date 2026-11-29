"""The panel's firewall rules through the routes: deleting a server removes them, the notice, the
setting and the How to connect line (spec game-firewall; design D3, D4, D5)."""

from __future__ import annotations

import logging

import pytest
import yaml
from markupsafe import escape

import database
from core import i18n, messages, runtime
from core.runtime import State


@pytest.fixture
def managed(logged_in_client):
    """Firewall management on (the default for operators; tests turn it on explicitly)."""
    logged_in_client.app.state.config["app"]["manage_firewall"] = True
    return logged_in_client


def _server(client, tmp_path, name="Gen"):
    (tmp_path / name).mkdir()
    return database.create_instance_sync(name, "generic", str(tmp_path / name))


def test_deleting_a_server_removes_its_rules(managed, tmp_path, firewall_calls):
    # Scenario "Delete a server"
    sid = _server(managed, tmp_path)
    response = managed.delete(f"/servers/{sid}", headers={"HX-Request": "true"})
    assert response.status_code == 204
    names = {args[5] for args in firewall_calls.commands}
    assert names == {f"name=Game Central Hub - server {sid} (UDP)", f"name=Game Central Hub - server {sid} (TCP)"}
    assert [args[3] for args in firewall_calls.commands] == ["delete", "delete", "show", "show"]
    assert database.get_instance_sync(sid) is None


def test_a_failed_removal_still_deletes_the_server_and_is_logged(managed, tmp_path, firewall_calls, caplog):
    # Scenario "Removal fails"
    firewall_calls.codes["show"] = 0          # the rule is still there after the delete
    sid = _server(managed, tmp_path)
    with caplog.at_level(logging.WARNING):
        assert managed.delete(f"/servers/{sid}", headers={"HX-Request": "true"}).status_code == 204
    assert database.get_instance_sync(sid) is None
    assert any(f"Game Central Hub - server {sid}" in record.getMessage() for record in caplog.records)


def test_with_management_off_deleting_touches_no_rule(logged_in_client, tmp_path, firewall_calls):
    # Scenario "Turned off"
    sid = _server(logged_in_client, tmp_path)
    assert logged_in_client.delete(f"/servers/{sid}", headers={"HX-Request": "true"}).status_code == 204
    assert firewall_calls.commands == []


# --- the notice, the setting and the How to connect block (spec game-firewall; design D4, D5) ---

def _shown(lang, key, **params):
    return str(escape(i18n.t(lang, key, **params)))


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_controls_show_the_firewall_notice_with_the_ports(logged_in_client, tmp_path, lang):
    # Scenario "Rule cannot be created"
    sid = _server(logged_in_client, tmp_path)
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, notice=messages.message("firewall.failed", ports="UDP 7777, 27015"))
    logged_in_client.cookies.set("lang", lang)
    html = logged_in_client.get(f"/servers/{sid}/controls").text
    assert 'data-firewall-notice="1"' in html
    assert _shown(lang, "firewall.failed", ports="UDP 7777, 27015") in html


def test_no_notice_after_a_successful_start(logged_in_client, tmp_path):
    # Scenario "Later start succeeds"
    sid = _server(logged_in_client, tmp_path)
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, notice=None)
    assert "data-firewall-notice" not in logged_in_client.get(f"/servers/{sid}/controls").text


def test_the_setting_is_on_by_default_and_can_be_turned_off(logged_in_client, config_file):
    # Scenarios "Default", "Turned off"
    cfg = logged_in_client.app.state.config
    cfg["app"].pop("manage_firewall", None)                 # an operator's config without the key
    page = logged_in_client.get("/settings").text
    assert 'id="manage-firewall"' in page and 'name="manage_firewall"' in page
    assert _shown("en", "settings.network.firewall") in page
    assert 'id="manage-firewall" name="manage_firewall" type="checkbox" value="1" checked' in page

    card = logged_in_client.post("/settings/firewall", data={}, headers={"HX-Request": "true"})
    assert card.status_code == 200 and _shown("en", "settings.network.firewall_saved") in card.text
    assert yaml.safe_load(config_file.read_text(encoding="utf-8"))["app"]["manage_firewall"] is False
    assert cfg["app"]["manage_firewall"] is False

    logged_in_client.post("/settings/firewall", data={"manage_firewall": "1"}, headers={"HX-Request": "true"})
    assert yaml.safe_load(config_file.read_text(encoding="utf-8"))["app"]["manage_firewall"] is True


def _conan(client, tmp_path):
    folder = tmp_path / "conan"
    folder.mkdir()
    return database.create_instance_sync("Conan", "conan_exiles_enhanced", str(folder))


def test_how_to_connect_says_the_panel_opens_the_ports(managed, tmp_path):
    sid = _conan(managed, tmp_path)
    page = managed.get(f"/servers/{sid}").text
    assert _shown("en", "connect.firewall.on", ports="UDP 7777, UDP 27015") in page


def test_how_to_connect_says_the_ports_are_not_opened_when_off(logged_in_client, tmp_path):
    # Scenario "Turned off": the server page says the panel does not open its ports
    sid = _conan(logged_in_client, tmp_path)
    page = logged_in_client.get(f"/servers/{sid}").text
    assert _shown("en", "connect.firewall.off", ports="UDP 7777, UDP 27015") in page
