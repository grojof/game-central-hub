"""The panel reconciles before serving requests, and leaves games running when it shuts down
(spec server-lifecycle "Reconciliation on panel start", "Games keep running when the panel restarts")."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import psutil
from fastapi.testclient import TestClient

import database
from core import runtime
from core.runtime import State


def test_startup_records_a_game_that_ended_while_the_panel_was_down(config_file, config_data, monkeypatch):
    import main

    monkeypatch.setattr(database, "_db_path", database._db_path)
    db = Path(config_data["paths"]["data"]) / "hub.db"
    database.migrate(db)
    monkeypatch.setattr(database, "_db_path", str(db))
    sid = database.create_instance_sync("Gone", "generic", str(Path(config_data["paths"]["servers_base"]) / "g"))
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.transition(sid, State.STARTING)
    runtime.transition(sid, State.RUNNING, pid=999999, pid_create_time=1.0, exe="C:/nowhere/game.exe")

    with TestClient(main.app) as client:
        assert client.get("/login").status_code == 200
        row = runtime.get_runtime(sid, initial=State.STOPPED)
        assert row["state"] == "crashed"
        assert row["last_reason"]["key"] == "exit.ended_while_panel_down"


def test_shutdown_does_not_stop_running_games(config_file, config_data, monkeypatch, tmp_path):
    import main
    from core import game_runs
    from tests.integration.test_game_runs import FakeDriver

    monkeypatch.setattr(database, "_db_path", database._db_path)
    mock = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"
    with TestClient(main.app):
        install = tmp_path / "game"
        install.mkdir()
        sid = database.create_instance_sync("Live", "generic", str(install))
        runtime.get_runtime(sid, initial=State.STOPPED)
        row = game_runs.start(sid, FakeDriver([sys.executable, str(mock)]), str(install), {}, config_data["paths"]["data"])
    try:
        assert psutil.pid_exists(row["pid"]) and psutil.Process(row["pid"]).is_running(), \
            "the panel stopping must leave the game running"
        assert not game_runs.is_watched(sid)
    finally:
        subprocess.run(["taskkill", "/PID", str(row["pid"]), "/T", "/F"], capture_output=True)


def test_startup_starts_again_a_game_that_was_running_when_the_machine_stopped(config_file, config_data, monkeypatch):
    # Scenario: Machine restarted by Windows Update (change unattended-servers D3)
    import json

    import main
    from core import game_runs
    from tests.helpers import wait_until

    monkeypatch.setenv("GAMEHUB_UNATTENDED", "1")
    monkeypatch.setattr(database, "_db_path", database._db_path)
    db = Path(config_data["paths"]["data"]) / "hub.db"
    database.migrate(db)
    monkeypatch.setattr(database, "_db_path", str(db))
    install = Path(config_data["paths"]["servers_base"]) / "back"
    install.mkdir(parents=True)
    mock = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"
    sid = database.create_instance_sync("Back", "generic", str(install),
                                        json.dumps({"executable": sys.executable, "arguments": str(mock)}))
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.transition(sid, State.STARTING)
    runtime.transition(sid, State.RUNNING, pid=999999, pid_create_time=1.0, exe="C:/nowhere/game.exe")

    with TestClient(main.app):
        try:
            wait_until(lambda: runtime.get_runtime(sid, initial=State.STOPPED)["state"] == "running"
                       and runtime.get_runtime(sid, initial=State.STOPPED)["restart_note"], timeout=30,
                       message="started again")
            row = runtime.get_runtime(sid, initial=State.STOPPED)
            assert row["restart_note"]["key"] == "restart.after_panel" and row["pid"] != 999999
        finally:
            game_runs.reset()
