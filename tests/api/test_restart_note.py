"""The server page says when and why a game was restarted automatically, or that it gave up (spec
server-lifecycle "Automatic restart after a crash"; change unattended-servers D2, task 3.2)."""

from __future__ import annotations

import pytest
from markupsafe import escape

import database
from core import game_runs, messages, runtime
from core.runtime import State

REASON = messages.message("exit.ended_while_panel_down")


def _server(tmp_path) -> int:
    (tmp_path / "Gen").mkdir()
    sid = database.create_instance_sync("Gen", "generic", str(tmp_path / "Gen"))
    runtime.get_runtime(sid, initial=State.STOPPED)
    return sid


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("key, params", [
    ("restart.done", {"at": "2026-11-29T05:00:12+00:00", "reason": REASON}),
    ("restart.gave_up", {"count": 3, "reason": REASON}),
    ("restart.after_panel", {"at": "2026-11-29T05:00:12+00:00"}),
])
def test_the_controls_show_the_restart_note_in_the_readers_language(logged_in_client, tmp_path, lang, key, params):
    sid = _server(tmp_path)
    note = messages.message(key, **params)
    runtime.update_fields(sid, restart_note=note)
    logged_in_client.cookies.set("lang", lang)
    html = logged_in_client.get(f"/servers/{sid}/controls").text
    assert 'data-restart-note="1"' in html
    assert str(escape(messages.render(note, lang))) in html
    assert ("text-bad" in html.split('data-restart-note="1"')[0].rsplit("<p", 1)[1]) == (key == "restart.gave_up")


def test_no_note_without_an_automatic_restart(logged_in_client, tmp_path):
    sid = _server(tmp_path)
    assert "data-restart-note" not in logged_in_client.get(f"/servers/{sid}/controls").text


def test_the_panel_sets_the_crash_hook_while_it_runs(config_file, guard_real_paths, monkeypatch):
    from fastapi.testclient import TestClient

    import main
    monkeypatch.setenv("GAMEHUB_UNATTENDED", "1")
    with TestClient(main.app):
        assert game_runs.on_crash is not None
    assert game_runs.on_crash is None


def test_the_test_suite_runs_the_panel_without_it(logged_in_client):
    assert game_runs.on_crash is None
