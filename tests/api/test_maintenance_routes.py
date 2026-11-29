"""The Maintenance card on the server page and the automatic backup mark (spec server-maintenance
"Maintenance settings and results on the server page"; change unattended-servers D7, task 5.1)."""

from __future__ import annotations

import re
from datetime import datetime

import pytest
from markupsafe import escape

import database
from core import i18n, messages, runtime, scheduler
from core.runtime import State


def _server(tmp_path, name="Gen") -> int:
    (tmp_path / name).mkdir()
    sid = database.create_instance_sync(name, "generic", str(tmp_path / name))
    runtime.get_runtime(sid, initial=State.STOPPED)
    return sid


def _shown(lang, key, **params) -> str:
    return str(escape(i18n.t(lang, key, **params)))


def _card(html: str) -> str:
    match = re.search(r'<section id="maintenance".*?</section>', html, re.S)
    assert match, "the Maintenance card is on the page"
    return match.group(0)


def _save(client, sid, **fields):
    data = {"maintenance_time": "05:00", "keep_auto_backups": "7", "auto_restart": "1", "maintenance_enabled": "1"}
    data.update({k: v for k, v in fields.items() if v is not None})
    for key in [k for k, v in fields.items() if v is None]:
        data.pop(key)
    return client.post(f"/servers/{sid}/maintenance", data=data)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_new_server_shows_the_defaults_the_next_run_and_no_last_run(logged_in_client, tmp_path, lang):
    # Scenario: Default for a new server
    sid = _server(tmp_path)
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.get(f"/servers/{sid}").text)
    assert re.search(r'id="auto-restart"[^>]*checked', card)
    assert re.search(r'id="maintenance-enabled"[^>]*checked', card)
    assert 'value="05:00"' in card and 'value="7"' in card
    nxt = scheduler.next_run(database.get_instance_sync(sid), datetime.now()).astimezone()
    assert str(escape(i18n.fmt_datetime(lang, nxt.isoformat()))) in card
    assert _shown(lang, "server.maintenance.never") in card


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_last_result_is_shown_in_the_readers_language(logged_in_client, tmp_path, lang):
    sid = _server(tmp_path)
    result = messages.message("maintenance.done_restarted", at="2026-11-29T05:01:00+01:00", file="Gen_20261129.zip")
    database.update_instance_settings_sync(sid, last_maintenance_result=messages.dumps(result))
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.get(f"/servers/{sid}").text)
    assert str(escape(messages.render(result, lang))) in card


def test_change_the_time_and_the_backups_to_keep(logged_in_client, tmp_path):
    # Scenario: Change the time
    sid = _server(tmp_path)
    response = _save(logged_in_client, sid, maintenance_time="04:30", keep_auto_backups="3")
    assert response.status_code == 200
    inst = database.get_instance_sync(sid)
    assert inst["maintenance_time"] == "04:30" and inst["keep_auto_backups"] == 3
    card = _card(response.text)
    assert 'value="04:30"' in card and 'value="3"' in card
    nxt = scheduler.next_run(inst, datetime.now()).astimezone()
    assert nxt.hour == 4 and nxt.minute == 30
    assert str(escape(i18n.fmt_datetime("en", nxt.isoformat()))) in card
    assert _shown("en", "server.maintenance.saved") in card


def test_turning_things_off_is_stored(logged_in_client, tmp_path):
    sid = _server(tmp_path)
    response = _save(logged_in_client, sid, auto_restart=None, maintenance_enabled=None)
    assert response.status_code == 200
    inst = database.get_instance_sync(sid)
    assert inst["auto_restart"] == 0 and inst["maintenance_enabled"] == 0
    card = _card(response.text)
    assert not re.search(r'id="auto-restart"[^>]*checked', card)
    assert _shown("en", "server.maintenance.off") in card


def test_a_time_already_past_today_runs_tomorrow_not_at_once(logged_in_client, tmp_path):
    # Saving must never trigger a maintenance (a stop) right away.
    sid = _server(tmp_path)
    now = datetime.now()
    earlier = now.replace(minute=0, second=0, microsecond=0)
    _save(logged_in_client, sid, maintenance_time=earlier.strftime("%H:%M"))
    inst = database.get_instance_sync(sid)
    assert scheduler.due(inst, now) is None
    nxt = scheduler.next_run(inst, now)
    assert nxt > now


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("field, value, key", [
    ("maintenance_time", "25:00", "server.maintenance.invalid_time"),
    ("maintenance_time", "", "server.maintenance.invalid_time"),
    ("keep_auto_backups", "0", "server.maintenance.invalid_keep"),
    ("keep_auto_backups", "101", "server.maintenance.invalid_keep"),
    ("keep_auto_backups", "seven", "server.maintenance.invalid_keep"),
])
def test_invalid_values_are_refused_and_nothing_is_saved(logged_in_client, tmp_path, lang, field, value, key):
    # Scenario: Invalid values
    sid = _server(tmp_path)
    logged_in_client.cookies.set("lang", lang)
    before = database.get_instance_sync(sid)
    response = _save(logged_in_client, sid, auto_restart=None, **{field: value})
    assert response.status_code == 422
    assert _shown(lang, key) in response.text
    assert database.get_instance_sync(sid) == before


def test_an_unknown_server_is_404(logged_in_client):
    assert logged_in_client.post("/servers/999/maintenance", data={}).status_code == 404


@pytest.mark.parametrize("lang", ["en", "es"])
def test_automatic_backups_are_marked_and_manual_ones_are_not(logged_in_client, tmp_path, lang):
    # Scenario: Automatic backup marked
    sid = _server(tmp_path)
    for name in ("manual.zip", "auto.zip"):     # the page drops records whose file is gone
        (tmp_path / name).write_bytes(b"zip")
    database.create_backup_record_sync(sid, "manual.zip", str(tmp_path / "manual.zip"), 1)
    database.create_backup_record_sync(sid, "auto.zip", str(tmp_path / "auto.zip"), 1, is_auto=True)
    logged_in_client.cookies.set("lang", lang)
    html = logged_in_client.get(f"/servers/{sid}").text
    rows = {}
    for row in re.findall(r'<tr id="backup-\d+".*?</tr>', html, re.S):
        rows[re.search(r'translate="no">([^<]+)<', row).group(1)] = row
    mark = _shown(lang, "server.backup.automatic")
    assert mark in rows["auto.zip"] and mark not in rows["manual.zip"]


# --- Game updates in the maintenance (change game-updates-and-disk D5, task 5.2) ---------------

def _steam_server(tmp_path, name="Ensh") -> int:
    (tmp_path / name).mkdir()
    sid = database.create_instance_sync(name, "enshrouded", str(tmp_path / name))
    runtime.get_runtime(sid, initial=State.NOT_INSTALLED)
    return sid


def test_a_steam_server_shows_the_game_updates_setting_on_by_default(logged_in_client, tmp_path):
    # Scenario: Default for a new server (game-updates)
    sid = _steam_server(tmp_path)
    card = _card(logged_in_client.get(f"/servers/{sid}").text)
    assert re.search(r'id="auto-update-game"[^>]*checked', card)
    assert _shown("en", "server.maintenance.auto_update_game") in card


def test_a_generic_server_has_no_game_updates_setting(logged_in_client, tmp_path):
    sid = _server(tmp_path)
    assert 'id="auto-update-game"' not in _card(logged_in_client.get(f"/servers/{sid}").text)


def test_turning_game_updates_off_is_stored(logged_in_client, tmp_path):
    # Scenario: Game updates setting
    sid = _steam_server(tmp_path)
    response = _save(logged_in_client, sid)          # the form without auto_update_game
    assert response.status_code == 200
    assert database.get_instance_sync(sid)["auto_update_game"] == 0
    assert not re.search(r'id="auto-update-game"[^>]*checked', _card(response.text))
    _save(logged_in_client, sid, auto_update_game="1")
    assert database.get_instance_sync(sid)["auto_update_game"] == 1


def test_saving_a_generic_server_leaves_its_game_updates_value_alone(logged_in_client, tmp_path):
    sid = _server(tmp_path)
    _save(logged_in_client, sid)
    assert database.get_instance_sync(sid)["auto_update_game"] == 1


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("result", [
    messages.message("maintenance.done_updated", at="2026-12-01T05:03:00+01:00", file="E_1.zip", old=26331994, new=26430253),
    messages.message("maintenance.update_failed", at="2026-12-01T05:03:00+01:00", file="E_1.zip",
                     reason=messages.message("steamcmd.no_space", path="D:/games", free_bytes=1024 ** 3, needed_bytes=2 * 1024 ** 3)),
])
def test_the_new_results_are_shown_in_the_readers_language(logged_in_client, tmp_path, lang, result):
    sid = _steam_server(tmp_path)
    database.update_instance_settings_sync(sid, last_maintenance_result=messages.dumps(result))
    logged_in_client.cookies.set("lang", lang)
    card = _card(logged_in_client.get(f"/servers/{sid}").text)
    assert str(escape(messages.render(result, lang))) in card
