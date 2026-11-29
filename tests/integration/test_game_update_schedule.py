"""Checking each Steam server for a game update, once a day (spec game-updates "The panel checks
each Steam game for an update"; change game-updates-and-disk D2, task 3.1)."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import database
from core import game_updates, jobs, messages

pytestmark = pytest.mark.integration
FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"


class SteamDriver:
    """A Steam game whose installation is the recorded Enshrouded manifest (build 26331994)."""
    steam_app_id = 2278520
    driver_name = "enshrouded"
    server_executable = None


class GenericDriver:
    steam_app_id = None
    driver_name = "generic"


@pytest.fixture
def env(db, tmp_path, monkeypatch):
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("FAKE_STEAMCMD_SCENARIO", str(scenario))
    steam_dir = tmp_path / "steamcmd"
    steam_dir.mkdir()
    monkeypatch.setattr(game_updates, "STEAMCMD", lambda cfg: ([sys.executable, str(FAKE)], steam_dir))
    cfg = {"paths": {"data": str(tmp_path / "data")}, "app": {}}

    def server(name="Ensh", installed=True, driver="enshrouded"):
        folder = tmp_path / name
        folder.mkdir()
        if installed:
            (folder / "steamapps").mkdir()
            shutil.copyfile(FIXTURES / "appmanifest_1963720.acf", folder / "steamapps" / "appmanifest_2278520.acf")
        return database.create_instance_sync(name, driver, str(folder))

    drivers = {"enshrouded": SteamDriver(), "generic": GenericDriver()}

    class Env:
        pass

    e = Env()
    e.cfg, e.server = cfg, server
    e.driver_for = lambda inst: drivers[inst["driver_name"]]
    e.runs = lambda *runs: scenario.write_text(json.dumps({"runs": list(runs)}), encoding="utf-8")
    e.calls = lambda: ([json.loads(x) for x in scenario.with_suffix(".json.calls").read_text().splitlines()]
                       if scenario.with_suffix(".json.calls").exists() else [])
    return e


NEWER = {"fixture": "app-info-2278520.txt", "exit_code": 0}      # Steam: 26430253; installed: 26331994


def _view(env, sid):
    inst = database.get_instance_sync(sid)
    return game_updates.view(inst, env.driver_for(inst))


def test_a_newer_build_on_steam_is_pending(env):
    # Scenario: Newer build on Steam
    sid = env.server()
    env.runs(NEWER)
    game_updates.check(database.get_instance_sync(sid), env.cfg, SteamDriver())
    view = _view(env, sid)
    assert view["installed"] == 26331994 and view["latest"] == 26430253 and view["pending"] is True
    assert view["error"] is None and view["checked_at"]


def test_the_same_build_is_up_to_date(env, tmp_path):
    # Scenario: Up to date
    sid = env.server()
    manifest = tmp_path / "Ensh" / "steamapps" / "appmanifest_2278520.acf"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("26331994", "26430253"), encoding="utf-8")
    env.runs(NEWER)
    game_updates.check(database.get_instance_sync(sid), env.cfg, SteamDriver())
    view = _view(env, sid)
    assert view["pending"] is False and view["installed"] == view["latest"] == 26430253


def test_a_failed_check_is_recorded_and_is_not_an_update(env):
    # Scenario: Steam not reachable
    sid = env.server()
    env.runs({"stdout": "Connecting anonymously to Steam Public...FAILED (No Connection)\n", "exit_code": 5})
    game_updates.check(database.get_instance_sync(sid), env.cfg, SteamDriver())
    view = _view(env, sid)
    assert view["pending"] is False and view["error"]["key"] == "game.check_failed"
    assert "No Connection" in messages.render(view["error"])


def test_a_failed_check_after_a_good_one_shows_the_failure(env):
    sid = env.server()
    env.runs(NEWER, {"stdout": "FAILED (No Connection)\n", "exit_code": 5})
    game_updates.check(database.get_instance_sync(sid), env.cfg, SteamDriver())
    game_updates.check(database.get_instance_sync(sid), env.cfg, SteamDriver())
    view = _view(env, sid)
    assert view["error"] is not None and view["pending"] is False


def test_steamcmd_not_found_is_recorded(env, monkeypatch):
    sid = env.server()
    monkeypatch.setattr(game_updates, "STEAMCMD", lambda cfg: None)
    game_updates.check(database.get_instance_sync(sid), env.cfg, SteamDriver())
    assert _view(env, sid)["error"]["key"] == "steamcmd.not_detected"
    assert env.calls() == []


def test_non_steam_or_not_installed_servers_have_no_view_and_are_not_checked(env):
    generic = env.server("Gen", installed=False, driver="generic")
    missing = env.server("Missing", installed=False)
    assert _view(env, generic) is None
    assert game_updates.check_one_due(datetime(2026, 12, 1, 5, 0), env.cfg, env.driver_for) is None
    assert env.calls() == []
    assert _view(env, missing)["installed"] is None


def test_one_server_per_tick_and_each_once_a_day(env):
    first, second = env.server("A"), env.server("B")
    env.runs(NEWER, NEWER, NEWER)
    now = datetime(2026, 12, 1, 5, 0)
    assert game_updates.check_one_due(now, env.cfg, env.driver_for) == first
    assert len(env.calls()) == 1
    assert game_updates.check_one_due(now, env.cfg, env.driver_for) == second
    assert game_updates.check_one_due(now + timedelta(hours=23), env.cfg, env.driver_for) is None
    assert len(env.calls()) == 2
    assert game_updates.check_one_due(now + timedelta(hours=24, minutes=1), env.cfg, env.driver_for) == first


def test_no_check_while_any_job_is_active(env):
    # Scenario: Install running (no SteamCMD check while any SteamCMD job runs)
    sid = env.server("A")
    other = env.server("B")
    jobs.create_job(other, "update")
    env.runs(NEWER)
    assert game_updates.check_one_due(datetime(2026, 12, 1, 5, 0), env.cfg, env.driver_for) is None
    assert env.calls() == []
    assert _view(env, sid)["checked_at"] is None


def test_the_scheduler_tick_runs_the_game_check(db, monkeypatch):
    import asyncio
    from core import scheduler
    seen = []
    monkeypatch.setattr(game_updates, "check_one_due", lambda now, cfg, driver_for: seen.append(now))

    async def scenario():
        task = asyncio.create_task(scheduler.run(lambda: {}, lambda inst: None, clock=lambda: datetime(2026, 12, 1), tick_s=0.01))
        for _ in range(500):
            if seen:
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert seen and seen[0] == datetime(2026, 12, 1)
