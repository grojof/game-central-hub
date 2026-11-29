"""Install, update, repair and cancel through the panel's HTTP routes (spec game-install-jobs,
server-lifecycle; task 8.1). SteamCMD is the fake that replays recorded output."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import database
from core import jobs, runtime
from core.runtime import State
from tests.helpers import wait_until

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"
APP_ID = 2278520  # Enshrouded's dedicated server
SUCCESS = f"Loading Steam API...OK\nSuccess! App '{APP_ID}' fully installed.\n"   # recorded line, this app id
WARMUP_OK = {"fixture": "second-run-quit.txt", "exit_code": 0}


@pytest.fixture
def steam(config_data, config_file, tmp_path, monkeypatch):
    """A SteamCMD path the panel accepts, whose sessions run the fake with a scenario."""
    import yaml

    from routers import servers

    steam_dir = tmp_path / "steamcmd"
    steam_dir.mkdir()
    (steam_dir / "steamcmd.exe").write_bytes(b"MZ")
    config_data["paths"]["steamcmd"] = str(steam_dir / "steamcmd.exe")
    config_file.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("FAKE_STEAMCMD_SCENARIO", str(scenario))
    monkeypatch.setattr(servers, "steamcmd_command", lambda path: [sys.executable, str(FAKE)])

    class Steam:
        def runs(self, runs):
            scenario.write_text(json.dumps({"runs": runs}), encoding="utf-8")

        def calls(self):
            path = scenario.with_suffix(".json.calls")
            return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []

    return Steam()


@pytest.fixture
def server(logged_in_client, tmp_path):
    response = logged_in_client.post("/servers", data={"name": "Ensh", "driver_name": "enshrouded",
                                                       "install_path": str(tmp_path / "ensh")}, follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _installed_run(**extra):
    return {"stdout": SUCCESS, "exit_code": 0, "manifest": "appmanifest_1007.acf",
            "files": ["enshrouded_server.exe"], **extra}


def _wait_job_done(sid):
    wait_until(lambda: jobs.active_job(sid) is None and jobs.last_job(sid) is not None, timeout=30,
               message="the job to finish")
    return jobs.last_job(sid)


def test_install_creates_a_job_and_the_server_becomes_stopped(logged_in_client, steam, server):
    # Scenarios: Install in progress / Installed game
    steam.runs([WARMUP_OK, _installed_run()])
    response = logged_in_client.post(f"/servers/{server}/install")
    assert response.status_code == 200 and "install/status" in response.text
    job = _wait_job_done(server)
    assert job["status"] == "succeeded" and job["kind"] == "install"
    assert runtime.get_runtime(server, initial=State.NOT_INSTALLED)["state"] == "stopped"
    status = logged_in_client.get(f"/servers/{server}/install/status")
    assert "installed and verified" in status.text
    assert "every 2s" not in status.text, "a finished job stops the polling"


def test_the_status_reads_the_job_record_after_a_restart(logged_in_client, steam, server):
    steam.runs([WARMUP_OK, _installed_run()])
    logged_in_client.post(f"/servers/{server}/install")
    _wait_job_done(server)
    database._engines.clear()   # as after a restart: nothing in memory
    assert "installed and verified" in logged_in_client.get(f"/servers/{server}/install/status").text


def test_a_second_install_is_refused_while_one_runs(logged_in_client, steam, server):
    # Scenario: Second install from the panel
    steam.runs([WARMUP_OK, _installed_run(grow_folder=60, step_seconds=0.05)])
    assert logged_in_client.post(f"/servers/{server}/install").status_code == 200
    wait_until(lambda: any("+app_update" in c for c in steam.calls()), timeout=15, message="the download to start")
    second = logged_in_client.post(f"/servers/{server}/install", data={"kind": "update"})
    assert second.status_code == 409
    assert "already in progress" in second.text
    _wait_job_done(server)
    assert sum("+app_update" in c for c in steam.calls()) == 1


def test_a_running_install_can_be_cancelled_from_the_panel(logged_in_client, steam, server):
    # Scenario: Cancel a running install
    steam.runs([WARMUP_OK, {"hang": True}])
    logged_in_client.post(f"/servers/{server}/install")
    wait_until(lambda: any("+app_update" in c for c in steam.calls()), timeout=15, message="the download to start")
    response = logged_in_client.post(f"/servers/{server}/install/cancel")
    assert response.status_code == 200
    job = _wait_job_done(server)
    assert job["status"] == "cancelled"
    assert runtime.get_runtime(server, initial=State.NOT_INSTALLED)["state"] == "not_installed"


def test_update_and_repair_are_separate_kinds(logged_in_client, steam, server):
    steam.runs([WARMUP_OK, _installed_run(), WARMUP_OK, _installed_run()])
    logged_in_client.post(f"/servers/{server}/install")
    _wait_job_done(server)
    logged_in_client.post(f"/servers/{server}/install", data={"kind": "repair"})
    job = _wait_job_done(server)
    assert job["kind"] == "repair"
    downloads = [c for c in steam.calls() if "+app_update" in c]
    assert "validate" in downloads[-1]


def test_an_unknown_kind_is_refused(logged_in_client, steam, server):
    # Invalid input: 422 (spec panel-ui "Outcomes use matching status codes")
    assert logged_in_client.post(f"/servers/{server}/install", data={"kind": "rm -rf"}).status_code == 422
    assert jobs.last_job(server) is None


# --- the Repair button (spec game-install-jobs "Repair from the server page"; change game-firewall-and-repair D7)

def test_the_page_of_an_installed_steam_game_offers_repair(logged_in_client, tmp_path, server):
    # Scenario "Repair an installed game": the page offers it; the button posts kind=repair
    page = logged_in_client.get(f"/servers/{server}").text
    assert 'id="btn-repair"' in page and "confirmRepair()" in page
    assert "kind: 'repair'" in page


def test_a_generic_server_offers_no_repair(logged_in_client, tmp_path):
    # Scenario "Repair not offered"
    (tmp_path / "gen").mkdir()
    response = logged_in_client.post("/servers", data={"name": "Gen", "driver_name": "generic",
                                                       "install_path": str(tmp_path / "gen")}, follow_redirects=False)
    sid = int(response.headers["location"].rsplit("/", 1)[1])
    assert 'id="btn-repair"' not in logged_in_client.get(f"/servers/{sid}").text


def test_repair_is_refused_while_the_game_runs(logged_in_client, steam, server):
    # Scenario "Repair while the game runs"
    steam.runs([WARMUP_OK, _installed_run()])
    logged_in_client.post(f"/servers/{server}/install")
    _wait_job_done(server)
    runtime.transition(server, State.STARTING)
    runtime.transition(server, State.RUNNING)
    before = jobs.last_job(server)["id"]
    response = logged_in_client.post(f"/servers/{server}/install", data={"kind": "repair"},
                                     headers={"HX-Request": "true"})
    assert response.status_code == 409
    assert jobs.last_job(server)["id"] == before, "no job was created"
