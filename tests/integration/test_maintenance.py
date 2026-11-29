"""One nightly maintenance, with real processes (spec server-maintenance; change unattended-servers
D5, task 4.3)."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

import database
from core import game_runs, jobs, maintenance, messages, runtime, server_service
from core.runtime import State
from tests.helpers import wait_until
from tests.integration.test_game_runs import FakeDriver

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"


class SaveDriver(FakeDriver):
    """The mock game, which saves on Ctrl+Break, with a save folder to back up."""
    stop_grace_s = 20

    def get_backup_paths(self, install_path):
        return [str(Path(install_path) / "saves")]


@pytest.fixture
def env(db, tmp_path):
    install = tmp_path / "game"
    (install / "saves").mkdir(parents=True)
    (install / "saves" / "world.sav").write_text("world", encoding="utf-8")
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    cfg = {"paths": {"data": str(tmp_path / "data"), "backups": str(tmp_path / "backups")},
           "app": {"manage_firewall": False}}
    driver = SaveDriver([sys.executable, str(MOCK), "--on-break", "save"])
    yield sid, install, cfg, driver
    game_runs.reset()


def _state(sid):
    return runtime.get_runtime(sid, initial=State.STOPPED)


def _result(sid) -> dict:
    return messages.loads(database.get_instance_sync(sid)["last_maintenance_result"])


def _running(sid, install, cfg, driver):
    row = game_runs.start(sid, driver, str(install), {}, cfg["paths"]["data"])
    wait_until(lambda: "starting ===" in Path(row["run_log"]).read_text(encoding="utf-8"), timeout=30,
               message="the game is up")
    return row


def _old_auto_backups(sid, folder: Path, count: int) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        path = folder / f"old_{i}.zip"
        path.write_bytes(b"zip")
        database.create_backup_record_sync(sid, path.name, str(path), 3, is_auto=True)
        paths.append(path)
    return paths


def test_a_running_game_is_stopped_backed_up_and_started_again(env):
    # Scenario: Running game at its maintenance time
    sid, install, cfg, driver = env
    first = _running(sid, install, cfg, driver)
    old = _old_auto_backups(sid, Path(cfg["paths"]["backups"]), 7)

    maintenance.run(sid, cfg, lambda inst: driver)

    row = _state(sid)
    assert row["state"] == "running" and row["pid"] != first["pid"]
    assert "closed by itself" in Path(first["run_log"]).read_text(encoding="utf-8")
    autos = [b for b in database.list_backups_sync(sid) if b["is_auto"]]
    assert len(autos) == 7, "pruned to the 7 newest"
    assert not old[0].exists() and all(p.exists() for p in old[1:])
    new = [b for b in autos if not b["filename"].startswith("old_")]
    assert len(new) == 1 and Path(new[0]["path"]).exists()
    result = _result(sid)
    assert result["key"] == "maintenance.done_restarted" and result["params"]["file"] == new[0]["filename"]


def test_a_stopped_game_is_only_backed_up(env):
    # Scenario: Stopped game
    sid, install, cfg, driver = env
    maintenance.run(sid, cfg, lambda inst: driver)
    assert _state(sid)["state"] == "stopped"
    autos = [b for b in database.list_backups_sync(sid) if b["is_auto"]]
    assert len(autos) == 1
    assert _result(sid)["key"] == "maintenance.done"


def test_an_active_job_skips_it(env):
    # Scenario: Job running at the maintenance time
    sid, install, cfg, driver = env
    first = _running(sid, install, cfg, driver)
    job = jobs.create_job(sid, "update")
    maintenance.run(sid, cfg, lambda inst: driver)
    row = _state(sid)
    assert row["state"] == "running" and row["pid"] == first["pid"], "the game was not touched"
    assert database.list_backups_sync(sid) == []
    assert _result(sid)["key"] == "maintenance.skipped_job"
    assert f"job {job['id']}" in messages.render(_result(sid))


def test_a_failed_backup_still_starts_the_game_again(env):
    # Scenario: Backup disk full
    sid, install, cfg, driver = env
    Path(cfg["paths"]["backups"]).write_text("not a folder", encoding="utf-8")   # cannot be written
    first = _running(sid, install, cfg, driver)
    maintenance.run(sid, cfg, lambda inst: driver)
    row = _state(sid)
    assert row["state"] == "running" and row["pid"] != first["pid"]
    result = _result(sid)
    assert result["key"] == "maintenance.backup_failed"
    assert result["params"]["reason"]["key"] == "backup.create.failed"
    assert database.list_backups_sync(sid) == []


def test_the_slot_is_recorded_before_the_run(env, monkeypatch):
    sid, install, cfg, driver = env
    seen = []
    monkeypatch.setattr(maintenance, "run", lambda server_id, *a, **k: seen.append(
        database.get_instance_sync(server_id)["last_maintenance_at"]))
    ran = maintenance.run_due(datetime(2026, 11, 29, 5, 0, 20), cfg, lambda inst: driver)
    assert ran == [sid]
    assert seen == ["2026-11-29T05:00:00"]
    assert maintenance.run_due(datetime(2026, 11, 29, 5, 0, 50), cfg, lambda inst: driver) == []
    assert seen == ["2026-11-29T05:00:00"]


def test_servers_with_the_maintenance_off_are_left_alone(env, monkeypatch):
    sid, install, cfg, driver = env
    database.update_instance_settings_sync(sid, maintenance_enabled=0)
    monkeypatch.setattr(maintenance, "run", lambda *a, **k: pytest.fail("must not run"))
    assert maintenance.run_due(datetime(2026, 11, 29, 5, 0, 20), cfg, lambda inst: driver) == []
