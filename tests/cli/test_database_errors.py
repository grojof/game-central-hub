"""The panel, the launcher and manage.py stop clearly on a database they cannot use, and manage.py
upgrades an old database by itself (spec panel-database, task 2.4)."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
import yaml

import database
from tests.unit.test_database_migrations import _old_database, _revision


def _hub_db(config_data) -> Path:
    data = Path(config_data["paths"]["data"])
    data.mkdir(parents=True, exist_ok=True)
    return data / "hub.db"


def _newer_database(path: Path) -> str:
    database.migrate(path)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("UPDATE alembic_version SET version_num = '9999'")
        conn.commit()
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def run_manage(config_file, monkeypatch, capsys):
    import manage

    def _run(*args: str):
        monkeypatch.setattr(sys, "argv", ["manage.py", *args])
        monkeypatch.setattr(database, "_db_path", database._db_path)  # restored after the test
        code = manage.main()
        return code, capsys.readouterr().out

    return _run


def test_manage_refuses_a_database_from_a_newer_panel(run_manage, config_data):
    db = _hub_db(config_data)
    digest = _newer_database(db)
    code, out = run_manage("servers")
    assert code == 2
    assert out.startswith("ERROR: ") and "newer version of the panel" in out
    assert hashlib.sha256(db.read_bytes()).hexdigest() == digest


def test_manage_first_after_an_update_upgrades_the_database(run_manage, config_data):
    # Scenario: manage.py first after an update
    db = _old_database(_hub_db(config_data))
    code, out = run_manage("servers")
    assert code == 0
    assert "1|Ensh|enshrouded|C:/gamehub/gameservers/ensh" in out
    assert _revision(db) == database.SCHEMA_HEAD


def test_launcher_stops_with_exit_code_2_on_a_newer_database(app_copy, tmp_path, config_data):
    # Through the real entry point, as the service runs it, on a copy of the app.
    db = _hub_db(config_data)
    digest = _newer_database(db)
    config = tmp_path / "launcher-config.yaml"
    config.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    result = subprocess.run([sys.executable, "run.py"], cwd=app_copy, capture_output=True, text=True,
                            timeout=60, env={**os.environ, "GAMEHUB_CONFIG": str(config)})
    assert result.returncode == 2
    assert "ERROR: " in result.stderr and "newer version of the panel" in result.stderr
    assert "Uvicorn running" not in result.stderr + result.stdout
    assert hashlib.sha256(db.read_bytes()).hexdigest() == digest


def test_panel_startup_fails_on_a_newer_database(config_file, config_data, monkeypatch):
    from fastapi.testclient import TestClient

    import main

    monkeypatch.setattr(database, "_db_path", database._db_path)
    _newer_database(_hub_db(config_data))
    with pytest.raises(database.DatabaseVersionError):
        with TestClient(main.app):
            pass
