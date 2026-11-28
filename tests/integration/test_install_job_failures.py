"""Known failures, retries, stalls and cancellation of the install job (spec game-install-jobs,
design D5.6). Uses the fake SteamCMD; recorded failures come from tests/fixtures/steamcmd."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import psutil
import pytest

from core import jobs, messages
from tests.helpers import wait_until
from tests.integration.test_install_job import INSTALLED_1007, WARMUP_OK, _download_calls, setup  # noqa: F401

pytestmark = pytest.mark.integration
NO_RESULT = {"fixture": "second-run-quit.txt", "exit_code": 0}


@pytest.fixture(autouse=True)
def kill_stray_processes():
    """Whatever a test does, no SteamCMD fake (or its child) outlives it, even in a red phase."""
    yield
    for child in psutil.Process().children(recursive=True):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass


def test_a_game_that_needs_a_steam_account_fails_once_with_an_explanation(setup):
    # Scenarios: Game needs a Steam account / Permanent failure is not retried
    setup.scenario([WARMUP_OK, {"fixture": "install-70-no-subscription.txt", "exit_code": 8}])
    job = setup.run(setup.request(app_id=70))
    assert job["status"] == "failed" and job["result"]["key"] == "job.failed.no_subscription"
    assert "Steam account" in messages.render(job["result"])
    assert len(_download_calls(setup.calls())) == 1


def test_an_invalid_app_id_fails_once_with_an_explanation(setup):
    setup.scenario([WARMUP_OK, {"fixture": "install-invalid-app.txt", "exit_code": 8}])
    job = setup.run(setup.request(app_id=999999999))
    assert job["result"]["key"] == "job.failed.missing_configuration"
    assert "999999999" in messages.render(job["result"])
    assert len(_download_calls(setup.calls())) == 1


def test_an_unrecognised_failure_gets_a_generic_message_with_the_last_lines(setup):
    # Scenario: Unrecognised failure (a reason that is not in the recordings is never guessed)
    unknown = "Loading Steam API...OK\nERROR! Failed to install app '1007' (Something nobody recorded)\n"
    setup.scenario([WARMUP_OK, {"stdout": unknown, "exit_code": 8}])
    job = setup.run(setup.request())
    assert job["result"]["key"] == "job.failed.steamcmd"
    text = messages.render(job["result"])
    assert "Something nobody recorded" in text and "Loading Steam API...OK" in text
    assert len(_download_calls(setup.calls())) == 1


def test_a_session_cut_off_once_is_retried_and_succeeds(setup):
    # Scenario: Session cut off once
    setup.scenario([WARMUP_OK, NO_RESULT, WARMUP_OK, INSTALLED_1007])
    job = setup.run(setup.request())
    assert job["status"] == "succeeded", messages.render(job["result"])
    assert job["attempt"] == 2
    assert "retrying" in Path(job["log_path"]).read_text(encoding="utf-8").lower()


def test_retries_are_exhausted_after_three_attempts(setup):
    # Scenario: Retries exhausted
    setup.scenario([WARMUP_OK, NO_RESULT] * 3)
    job = setup.run(setup.request())
    assert job["status"] == "failed" and job["result"]["key"] == "job.failed.no_result"
    assert job["result"]["params"]["count"] == 3   # attempts (a plural text)
    assert "3 time" in messages.render(job["result"])
    assert len(_download_calls(setup.calls())) == 3


def test_retries_wait_longer_each_time(setup):
    setup.scenario([WARMUP_OK, NO_RESULT] * 3)
    started = time.monotonic()
    setup.run(setup.request(retry_delays=(0.3, 0.6)))
    assert time.monotonic() - started >= 0.9


def _pid_file_child(setup) -> int:
    pid_file = setup.install_dir.parent / "steamcmd" / "fake-child.pid"
    wait_until(lambda: pid_file.exists() and pid_file.read_text(), timeout=15, message="SteamCMD's child process")
    return int(pid_file.read_text())


def test_a_long_silent_download_is_not_a_stall(setup):
    # Scenario: Long silent download is not a stall (stdout silent, but the folder keeps growing)
    setup.scenario([WARMUP_OK, {**INSTALLED_1007, "grow_folder": 30, "step_seconds": 0.05}])
    job = setup.run(setup.request(stall_seconds=0.5))
    assert job["status"] == "succeeded", messages.render(job["result"])


def test_a_hanging_steamcmd_is_stopped_with_its_children(setup):
    # Scenario: SteamCMD hangs (no output, no log entry, no folder growth)
    setup.scenario([WARMUP_OK, {"hang": True, "spawn_child": True}])
    job = jobs.create_job(setup.server_id, "install")
    result: list[dict] = []
    worker = threading.Thread(daemon=True, target=lambda: result.append(
        __import__("core.steamcmd_job", fromlist=["x"]).run_install_job(job["id"], setup.request(stall_seconds=1.0))))
    worker.start()
    child = _pid_file_child(setup)
    worker.join(timeout=20)
    assert result and result[0]["status"] == "failed" and result[0]["result"]["key"] == "job.failed.stalled"
    assert "stopped working" in messages.render(result[0]["result"])
    wait_until(lambda: not psutil.pid_exists(child), timeout=15, message="SteamCMD's child to be killed")


def test_a_running_install_can_be_cancelled(setup):
    # Scenario: Cancel a running install
    setup.scenario([WARMUP_OK, {"hang": True, "spawn_child": True}])
    job = jobs.create_job(setup.server_id, "install")
    result: list[dict] = []
    from core import steamcmd_job

    worker = threading.Thread(daemon=True, target=lambda: result.append(steamcmd_job.run_install_job(job["id"], setup.request())))
    worker.start()
    child = _pid_file_child(setup)
    wait_until(lambda: jobs.request_cancel(job["id"]), timeout=15, message="the job to accept a cancel")
    worker.join(timeout=20)
    assert result and result[0]["status"] == "cancelled"
    wait_until(lambda: not psutil.pid_exists(child), timeout=15, message="SteamCMD's child to be killed")
    assert jobs.active_job(setup.server_id) is None
    assert jobs.create_job(setup.server_id, "install")["status"] == "queued"
