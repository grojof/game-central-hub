"""The nightly maintenance installs a pending game update (spec server-maintenance "Nightly
maintenance stops, backs up and starts the game", "A failed backup does not leave the game down";
spec game-updates "The maintenance can install game updates"; change game-updates-and-disk D4,
task 5.1). The mock game plays the server; the update is a real job run by the fake SteamCMD with
recorded output. The Steam check itself is covered by test_game_check / test_game_update_schedule.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

import database
from core import disk, game_runs, game_updates, jobs, maintenance, messages, runtime
from core.runtime import State
from tests.helpers import wait_until
from tests.integration.test_game_runs import FakeDriver

pytestmark = pytest.mark.integration
MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"
FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"
INSTALLED, NEW = 26331994, 26430253
WARMUP_OK = {"fixture": "second-run-quit.txt", "exit_code": 0}
UPDATED = {"fixture": "download-1963720.txt", "exit_code": 0, "manifest": "appmanifest_1963720.acf",
           "manifest_build": str(NEW), "files": ["server.exe"]}
FAILED = {"fixture": "install-invalid-app.txt", "exit_code": 8}


class SteamGame(FakeDriver):
    """The mock game as a Steam game (app 1963720) with a save folder."""
    steam_app_id = 1963720
    server_executable = "server.exe"
    stop_grace_s = 20

    def get_backup_paths(self, install_path):
        return [str(Path(install_path) / "saves")]

    def pre_update(self, install_path):
        pass


@pytest.fixture
def env(db, tmp_path, monkeypatch):
    install = tmp_path / "game"
    (install / "saves").mkdir(parents=True)
    (install / "saves" / "world.sav").write_text("world", encoding="utf-8")
    (install / "steamapps").mkdir()
    shutil.copyfile(FIXTURES / "appmanifest_1963720.acf", install / "steamapps" / "appmanifest_1963720.acf")
    (install / "server.exe").touch()
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("FAKE_STEAMCMD_SCENARIO", str(scenario))
    steam_dir = tmp_path / "steamcmd"
    steam_dir.mkdir()
    monkeypatch.setattr(game_updates, "STEAMCMD", lambda cfg: ([sys.executable, str(FAKE)], steam_dir))
    monkeypatch.setattr(maintenance, "UPDATE_REQUEST", {"retry_delays": (0.01, 0.01), "sample_interval": 0.05})
    checks = []

    def found(build):
        def check(inst, cfg, driver, now=None):
            checks.append(inst["id"])
            database.update_instance_settings_sync(inst["id"], game_build_latest=build,
                                                   game_checked_at="2026-12-01T05:00:00+01:00", game_check_error=None)
        monkeypatch.setattr(game_updates, "check", check)

    found(NEW)
    cfg = {"paths": {"data": str(tmp_path / "data"), "backups": str(tmp_path / "backups")},
           "app": {"manage_firewall": False}}
    driver = SteamGame([sys.executable, str(MOCK), "--on-break", "save"])

    class Env:
        pass

    e = Env()
    e.sid, e.install, e.cfg, e.driver, e.checks, e.found = sid, install, cfg, driver, checks, found
    e.runs = lambda *runs: scenario.write_text(json.dumps({"runs": list(runs)}), encoding="utf-8")
    e.calls = lambda: ([json.loads(x) for x in scenario.with_suffix(".json.calls").read_text().splitlines()]
                       if scenario.with_suffix(".json.calls").exists() else [])
    yield e
    game_runs.reset()


def _running(env):
    row = game_runs.start(env.sid, env.driver, str(env.install), {}, env.cfg["paths"]["data"])
    wait_until(lambda: "starting ===" in Path(row["run_log"]).read_text(encoding="utf-8"), timeout=30, message="up")
    return row


def _state(env):
    return runtime.get_runtime(env.sid, initial=State.STOPPED)


def _result(env) -> dict:
    return messages.loads(database.get_instance_sync(env.sid)["last_maintenance_result"])


def _view(env):
    return game_updates.view(database.get_instance_sync(env.sid), env.driver)


def _update_calls(env):
    return [c for c in env.calls() if "+app_update" in c]


def test_a_pending_update_is_installed_between_the_backup_and_the_start(env):
    # Scenario: Pending game update
    first = _running(env)
    env.runs(WARMUP_OK, UPDATED)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert env.checks == [env.sid], "a fresh check runs first"
    row = _state(env)
    assert row["state"] == "running" and row["pid"] != first["pid"]
    assert len(_update_calls(env)) == 1
    job = jobs.last_job(env.sid)
    assert job["kind"] == "update" and job["status"] == "succeeded"
    autos = [b for b in database.list_backups_sync(env.sid) if b["is_auto"]]
    assert len(autos) == 1
    result = _result(env)
    assert result["key"] == "maintenance.done_updated"
    assert result["params"]["old"] == INSTALLED and result["params"]["new"] == NEW
    assert _view(env)["pending"] is False


def test_with_the_setting_off_there_is_no_update(env):
    # Scenario: Turned off
    database.update_instance_settings_sync(env.sid, auto_update_game=0, game_build_latest=NEW)
    _running(env)
    env.runs(WARMUP_OK, UPDATED)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert _update_calls(env) == [] and jobs.last_job(env.sid) is None
    assert _state(env)["state"] == "running"
    assert _result(env)["key"] == "maintenance.done_restarted"
    assert _view(env)["pending"] is True, "the notice stays"


def test_no_pending_update_means_no_job(env):
    env.found(INSTALLED)
    _running(env)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert jobs.last_job(env.sid) is None and _result(env)["key"] == "maintenance.done_restarted"


def test_a_failing_update_still_starts_the_game(env):
    # Scenario: Game update fails
    _running(env)
    env.runs(WARMUP_OK, FAILED, FAILED, FAILED)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert _state(env)["state"] == "running"
    assert jobs.last_job(env.sid)["status"] == "failed"
    result = _result(env)
    assert result["key"] == "maintenance.update_failed"
    assert messages.render(result["params"]["reason"])


def test_a_failed_backup_installs_no_update(env):
    # Scenario: Backup fails before an update
    Path(env.cfg["paths"]["backups"]).write_text("not a folder", encoding="utf-8")
    _running(env)
    env.runs(WARMUP_OK, UPDATED)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert _update_calls(env) == [] and jobs.last_job(env.sid) is None
    assert _state(env)["state"] == "running"
    assert _result(env)["key"] == "maintenance.backup_failed"


def test_an_update_refused_for_lack_of_space_still_starts_the_game(env, monkeypatch):
    _running(env)
    monkeypatch.setattr(disk, "USAGE", lambda path: disk.Usage(total=100 * 1024 ** 3, free=1024 ** 3))
    env.runs(WARMUP_OK, UPDATED)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert _update_calls(env) == []
    assert _state(env)["state"] == "running"
    result = _result(env)
    assert result["key"] == "maintenance.update_failed"
    assert result["params"]["reason"]["key"] == "steamcmd.no_space"


def test_a_failed_fresh_check_does_not_stop_the_maintenance(env, monkeypatch):
    def failing(inst, cfg, driver, now=None):
        database.update_instance_settings_sync(inst["id"], game_check_error=messages.dumps(
            messages.message("game.check_failed", reason="FAILED (No Connection)")))
    monkeypatch.setattr(game_updates, "check", failing)
    database.update_instance_settings_sync(env.sid, game_build_latest=NEW)
    _running(env)
    maintenance.run(env.sid, env.cfg, lambda inst: env.driver)
    assert _state(env)["state"] == "running" and jobs.last_job(env.sid) is None
    assert _result(env)["key"] == "maintenance.done_restarted"
