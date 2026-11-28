"""Job records and the one-active-job lock (spec game-install-jobs, design D3/D4)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psutil
import pytest

import database
from core import jobs, messages
from core.jobs import JobBusyError

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def servers(db):
    return (database.create_instance_sync("A", "enshrouded", "C:/g/a"),
            database.create_instance_sync("B", "enshrouded", "C:/g/b"))


def test_a_job_records_its_owner_and_lifecycle(servers):
    a, _ = servers
    job = jobs.create_job(a, "install")
    assert job["status"] == "queued" and job["kind"] == "install" and job["created_at"]
    assert job["owner_pid"] == os.getpid() and job["owner_kind"] == "panel"
    assert job["owner_create_time"] == pytest.approx(psutil.Process().create_time(), abs=0.01)
    job = jobs.start_job(job["id"])
    assert job["status"] == "running" and job["started_at"] and job["attempt"] == 1


def test_job_outcome_survives_a_panel_restart(servers):
    # Scenario: Job outcome survives a panel restart
    a, _ = servers
    job = jobs.start_job(jobs.create_job(a, "install")["id"])
    result = messages.message("job.succeeded.installed")
    jobs.finish_job(job["id"], "succeeded", result)
    database._engines.clear()  # a new engine, as after a restart
    last = jobs.last_job(a)
    assert last["id"] == job["id"] and last["status"] == "succeeded" and last["ended_at"]
    assert last["result"] == result
    assert jobs.active_job(a) is None


def test_progress_is_stored(servers):
    # Scenario: Progress is visible while downloading (storage part)
    a, _ = servers
    job = jobs.start_job(jobs.create_job(a, "install")["id"])
    jobs.update_progress(job["id"], progress=42.5, phase="downloading", force=True)
    stored = jobs.get_job(job["id"])
    assert stored["progress"] == 42.5 and stored["phase"] == "downloading"


def test_progress_writes_are_throttled(servers):
    a, _ = servers
    job = jobs.start_job(jobs.create_job(a, "install")["id"])
    jobs.update_progress(job["id"], progress=10, force=True)
    jobs.update_progress(job["id"], progress=11)          # within the throttle window: skipped
    assert jobs.get_job(job["id"])["progress"] == 10
    jobs.update_progress(job["id"], progress=12, force=True)
    assert jobs.get_job(job["id"])["progress"] == 12


def test_a_second_active_job_on_the_same_server_is_refused_naming_the_active_one(servers):
    # Scenario: Second install from the panel
    a, _ = servers
    first = jobs.create_job(a, "install")
    with pytest.raises(JobBusyError) as excinfo:
        jobs.create_job(a, "update")
    assert excinfo.value.job["id"] == first["id"]
    text = messages.render(excinfo.value.message)
    assert "install" in text.lower() and "in progress" in text.lower()
    assert [j["id"] for j in jobs.list_jobs(a)] == [first["id"]]


def test_a_finished_job_frees_the_server(servers):
    a, _ = servers
    first = jobs.start_job(jobs.create_job(a, "install")["id"])
    jobs.finish_job(first["id"], "failed", messages.message("job.failed.not_downloaded"))
    assert jobs.create_job(a, "install")["status"] == "queued"


def test_other_servers_are_not_blocked(servers):
    # Scenario: Other servers are not blocked
    a, b = servers
    jobs.create_job(a, "install")
    assert jobs.create_job(b, "install")["server_id"] == b


def test_the_lock_holds_across_processes(servers):
    # The panel and manage.py are separate processes sharing the database file.
    a, _ = servers
    first = jobs.create_job(a, "install")
    code = (
        "import sys, database; from core import jobs\n"
        f"database._db_path = {database._db_path!r}\n"
        "try:\n"
        f"    jobs.create_job({a}, 'install', owner_kind='cli')\n"
        "except jobs.JobBusyError as e:\n"
        "    print('BUSY', e.job['id']); sys.exit(3)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 3, result.stderr
    assert result.stdout.strip() == f"BUSY {first['id']}"


def test_finishing_with_an_unknown_status_is_refused(servers):
    a, _ = servers
    job = jobs.create_job(a, "install")
    with pytest.raises(ValueError):
        jobs.finish_job(job["id"], "running", None)


def test_cancel_registry(servers):
    a, _ = servers
    job = jobs.start_job(jobs.create_job(a, "install")["id"])
    event = jobs.register_cancel(job["id"])
    assert not event.is_set()
    assert jobs.request_cancel(job["id"]) is True
    assert event.is_set()
    jobs.unregister_cancel(job["id"])
    assert jobs.request_cancel(job["id"]) is False   # no longer running in this process
