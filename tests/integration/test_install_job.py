"""The install job end to end with real processes, using the fake SteamCMD that replays recorded
output (spec game-install-jobs, design D5)."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

import database
from core import jobs, messages, runtime, steamcmd_job as sj
from core.runtime import State
from tests.helpers import wait_until

pytestmark = pytest.mark.integration

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"
WARMUP_OK = {"fixture": "second-run-quit.txt", "exit_code": 0}
INSTALLED_1007 = {"fixture": "install-1007-validate.txt", "exit_code": 0, "manifest": "appmanifest_1007.acf",
                  "files": ["server.exe"]}


@pytest.fixture
def setup(db, tmp_path, monkeypatch):
    server_id = database.create_instance_sync("Game", "enshrouded", str(tmp_path / "game"))
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("FAKE_STEAMCMD_SCENARIO", str(scenario))
    steam_dir = tmp_path / "steamcmd"
    steam_dir.mkdir()

    class Setup:
        install_dir = tmp_path / "game"
        data_dir = tmp_path / "data"

        def scenario(self, runs):
            scenario.write_text(json.dumps({"runs": runs}), encoding="utf-8")

        def calls(self):
            path = scenario.with_suffix(".json.calls")
            return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

        def request(self, kind="install", app_id=1007, executable="server.exe", **overrides):
            values = dict(server_id=server_id, kind=kind, app_id=app_id, install_dir=self.install_dir,
                          server_executable=executable, steamcmd=[sys.executable, str(FAKE)],
                          steamcmd_dir=steam_dir, data_dir=self.data_dir, retry_delays=(0.01, 0.01),
                          sample_interval=0.05)
            values.update(overrides)
            return sj.InstallRequest(**values)

        def run(self, request):
            job = jobs.create_job(server_id, request.kind)
            return sj.run_install_job(job["id"], request)

        def install_existing(self):
            (self.install_dir / "steamapps").mkdir(parents=True, exist_ok=True)
            fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"
            (self.install_dir / "steamapps" / "appmanifest_1007.acf").write_bytes((fixtures / "appmanifest_1007.acf").read_bytes())
            (self.install_dir / "server.exe").touch()
            runtime.get_runtime(server_id, initial=State.STOPPED)

    s = Setup()
    s.server_id = server_id
    return s


def _download_calls(calls):
    return [c for c in calls if "+app_update" in c]


def test_steamcmd_exiting_0_without_downloading_fails_saying_so(setup):
    # Scenario: SteamCMD exits with 0 without downloading (every attempt ends with no result line)
    setup.scenario([WARMUP_OK, {"fixture": "second-run-quit.txt", "exit_code": 0}] * 3)
    job = setup.run(setup.request())
    assert job["status"] == "failed"
    text = messages.render(job["result"])
    assert "not downloaded" in text and "Start the install again" in text
    assert runtime.get_runtime(setup.server_id, initial=State.NOT_INSTALLED)["state"] == "not_installed"


def test_a_complete_install_succeeds_and_the_server_is_stopped(setup):
    # Scenario: Complete install
    setup.scenario([WARMUP_OK, INSTALLED_1007])
    job = setup.run(setup.request())
    assert job["status"] == "succeeded", messages.render(job["result"])
    assert job["result"]["key"] == "job.succeeded.installed"
    assert runtime.get_runtime(setup.server_id, initial=State.NOT_INSTALLED)["state"] == "stopped"


def test_a_missing_executable_fails_naming_it(setup):
    # Scenario: Executable missing after a reported success
    setup.scenario([WARMUP_OK, {**INSTALLED_1007, "files": []}])
    job = setup.run(setup.request())
    assert job["status"] == "failed"
    assert "server.exe" in messages.render(job["result"])


def test_an_up_to_date_server_succeeds_saying_so(setup):
    # Scenario: Server already up to date
    setup.install_existing()
    setup.scenario([WARMUP_OK, {"fixture": "update-1007-up-to-date.txt", "exit_code": 0}])
    job = setup.run(setup.request(kind="update"))
    assert job["status"] == "succeeded" and job["result"]["key"] == "job.succeeded.up_to_date"
    assert runtime.get_runtime(setup.server_id, initial=State.STOPPED)["state"] == "stopped"


def test_a_fresh_steamcmd_finishes_updating_itself_before_the_download(setup):
    # Scenario: Fresh SteamCMD updates itself (exit 7 = updated and relaunched, recorded)
    setup.scenario([{"fixture": "first-run-self-update.txt", "exit_code": 7}, WARMUP_OK, INSTALLED_1007])
    job = setup.run(setup.request())
    assert job["status"] == "succeeded", messages.render(job["result"])
    calls = setup.calls()
    assert calls[0] == ["+quit"] and calls[1] == ["+quit"] and "+app_update" in calls[2]
    assert len(_download_calls(calls)) == 1


def test_an_update_does_not_validate(setup):
    # Scenario: Update does not validate
    setup.install_existing()
    setup.scenario([WARMUP_OK, {"fixture": "update-1007-up-to-date.txt", "exit_code": 0}])
    setup.run(setup.request(kind="update"))
    assert "validate" not in _download_calls(setup.calls())[0]


def test_a_repair_validates(setup):
    # Scenario: Repair validates
    setup.install_existing()
    setup.scenario([WARMUP_OK, INSTALLED_1007])
    setup.run(setup.request(kind="repair"))
    assert "validate" in _download_calls(setup.calls())[0]


def test_a_first_install_validates(setup):
    setup.scenario([WARMUP_OK, INSTALLED_1007])
    setup.run(setup.request())
    args = _download_calls(setup.calls())[0]
    assert "validate" in args
    assert args[:4] == ["+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1"]
    assert args[args.index("+login") + 1] == "anonymous"


def test_progress_is_visible_while_downloading(setup):
    # Scenario: Progress is visible while downloading (stdout says nothing until the end, as recorded)
    setup.scenario([WARMUP_OK, {
        "manifest_at_start": "appmanifest_1963720.during-1.acf", "step_seconds": 0.05, "grow_folder": 60,
        "content_log": ["AppID 1963720 App update changed : Running Update,Downloading,Staging,"] * 60,
        "fixture": "download-1963720.txt", "manifest": "appmanifest_1963720.acf", "files": ["server.exe"]}])
    request = setup.request(app_id=1963720)
    job = jobs.create_job(setup.server_id, "install")
    seen: list[dict] = []
    worker = threading.Thread(target=lambda: seen.append(sj.run_install_job(job["id"], request)))
    worker.start()
    try:
        wait_until(lambda: (jobs.get_job(job["id"]) or {}).get("phase") == "downloading"
                   and jobs.get_job(job["id"])["progress"] is not None, timeout=15,
                   message="progress while downloading")
        running = jobs.get_job(job["id"])
        assert running["status"] == "running" and 0 <= running["progress"] < 100
        assert runtime.get_runtime(setup.server_id, initial=State.NOT_INSTALLED)["state"] == "installing"
    finally:
        worker.join(timeout=30)
    assert seen and seen[0]["status"] == "succeeded", messages.render(seen[0]["result"])


def test_the_job_log_has_every_line_with_its_time(setup):
    setup.scenario([WARMUP_OK, INSTALLED_1007])
    job = setup.run(setup.request())
    log = Path(job["log_path"])
    assert log == setup.data_dir / "jobs" / f"{job['id']}.log"
    text = log.read_text(encoding="utf-8")
    assert "Success! App '1007' fully installed." in text
    assert "succeeded" in text.lower()


def test_installed_check_used_for_the_initial_state(setup):
    assert sj.is_installed(setup.install_dir, 1007, "server.exe") is False
    setup.install_existing()
    assert sj.is_installed(setup.install_dir, 1007, "server.exe") is True
    assert sj.is_installed(setup.install_dir, 1007, "other.exe") is False
