"""Actions refused while a job runs, and start/stop through the stored state (spec game-install-jobs
"Actions refused while a job is active", server-lifecycle; task 8.2)."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

import database
from core import jobs, runtime
from core.runtime import State
from tests.helpers import wait_until

MOCK = Path(__file__).resolve().parents[2] / "tools" / "mock_server.py"


def _create(client, name, driver, path):
    response = client.post("/servers", data={"name": name, "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


@pytest.fixture
def busy(logged_in_client, tmp_path):
    """A server with an install job running (started from an earlier page, as far as the request knows)."""
    install = tmp_path / "ensh"
    install.mkdir()
    (install / "world.sav").write_text("original", encoding="utf-8")
    sid = _create(logged_in_client, "Ensh", "enshrouded", install)
    job = jobs.create_job(sid, "install")
    return sid, install, job


def _assert_busy(response):
    assert response.status_code == 409
    assert "already in progress" in response.text and "install" in response.text.lower()


def test_start_during_an_install_is_refused(logged_in_client, busy):
    # Scenario: Start during an install (the request comes from a page loaded before it began)
    sid, _, _ = busy
    _assert_busy(logged_in_client.post(f"/servers/{sid}/start"))
    assert runtime.get_runtime(sid, initial=State.NOT_INSTALLED)["state"] in ("not_installed", "stopped")


def test_restart_during_an_install_is_refused(logged_in_client, busy):
    sid, _, _ = busy
    _assert_busy(logged_in_client.post(f"/servers/{sid}/restart"))


def test_restore_during_an_install_is_refused(logged_in_client, busy, tmp_path):
    # Scenario: Restore during an install
    sid, install, _ = busy
    archive = tmp_path / "b.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("world.sav", "from the backup")
    bid = database.create_backup_record_sync(sid, "b.zip", str(archive), archive.stat().st_size)
    _assert_busy(logged_in_client.post(f"/servers/{sid}/restore/{bid}"))
    assert (install / "world.sav").read_text(encoding="utf-8") == "original"


def test_delete_during_an_install_is_refused(logged_in_client, busy):
    # Scenario: Delete during an install
    sid, install, _ = busy
    _assert_busy(logged_in_client.delete(f"/servers/{sid}", follow_redirects=False))
    assert database.get_instance_sync(sid) is not None and install.exists()


def test_backup_during_an_install_is_refused(logged_in_client, busy):
    sid, _, _ = busy
    _assert_busy(logged_in_client.post(f"/servers/{sid}/backup"))
    assert database.list_backups_sync(sid) == []


def test_mod_download_during_an_install_is_refused(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "Conan", "conan_exiles_enhanced", tmp_path / "conan")
    jobs.create_job(sid, "update")
    response = logged_in_client.post(f"/servers/{sid}/mods", json={"mod_id": "880454836"})
    assert response.status_code == 409 and "already in progress" in response.text


def test_actions_are_allowed_again_when_the_job_ends(logged_in_client, busy):
    sid, _, job = busy
    jobs.finish_job(job["id"], "failed", None)
    response = logged_in_client.post(f"/servers/{sid}/backup")
    assert response.status_code == 200


@pytest.fixture
def generic(logged_in_client, tmp_path):
    install = tmp_path / "generic"
    install.mkdir()
    sid = _create(logged_in_client, "Mock", "generic", install)
    database.update_instance_config_sync(sid, json.dumps({"executable": sys.executable, "arguments": str(MOCK)}))
    return sid


def test_start_and_stop_go_through_the_stored_state(logged_in_client, generic):
    # Scenarios: Start an installed server / Stop a running server
    response = logged_in_client.post(f"/servers/{generic}/start")
    assert response.status_code == 200 and 'data-running="1"' in response.text
    row = runtime.get_runtime(generic, initial=State.STOPPED)
    assert row["state"] == "running" and row["pid"]
    controls = logged_in_client.get(f"/servers/{generic}/controls")
    assert 'data-running="1"' in controls.text and "Running" in controls.text
    assert 'data-status="running"' in logged_in_client.get(f"/api/stats/{generic}").text   # dashboard card
    assert "Mock" in logged_in_client.get("/").text
    response = logged_in_client.post(f"/servers/{generic}/stop")
    assert response.status_code == 200
    wait_until(lambda: runtime.get_runtime(generic, initial=State.STOPPED)["state"] == "stopped", timeout=20,
               message="the server to stop")
    assert 'data-running="0"' in logged_in_client.get(f"/servers/{generic}/controls").text


def test_a_second_start_is_refused_while_running(logged_in_client, generic):
    assert logged_in_client.post(f"/servers/{generic}/start").status_code == 200
    second = logged_in_client.post(f"/servers/{generic}/start")
    assert second.status_code == 409 and "already starting or running" in second.text
    logged_in_client.post(f"/servers/{generic}/stop")


def test_restore_is_refused_while_the_game_runs(logged_in_client, generic, tmp_path):
    archive = tmp_path / "g.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("x.txt", "x")
    bid = database.create_backup_record_sync(generic, "g.zip", str(archive), archive.stat().st_size)
    logged_in_client.post(f"/servers/{generic}/start")
    response = logged_in_client.post(f"/servers/{generic}/restore/{bid}")
    from core import i18n

    assert response.status_code == 409 and i18n.t("en", "backup.restore.stop_first") in response.text
    logged_in_client.post(f"/servers/{generic}/stop")


def test_deleting_a_running_server_stops_its_game_first(logged_in_client, generic):
    import psutil

    logged_in_client.post(f"/servers/{generic}/start")
    pid = runtime.get_runtime(generic, initial=State.STOPPED)["pid"]
    response = logged_in_client.delete(f"/servers/{generic}", follow_redirects=False)
    assert response.status_code == 303
    wait_until(lambda: not psutil.pid_exists(pid), timeout=20, message="the game to be stopped")
    assert database.get_instance_sync(generic) is None
