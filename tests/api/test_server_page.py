"""The server page shows the stored state, the job and the last crash, and serves its logs safely
(task 8.4)."""

from __future__ import annotations

from pathlib import Path

import pytest

import database
from core import jobs, messages, runtime
from core.logfiles import LogWriter
from core.runtime import State


@pytest.fixture
def server(logged_in_client, tmp_path):
    response = logged_in_client.post("/servers", data={"name": "Ensh", "driver_name": "enshrouded",
                                                       "install_path": str(tmp_path / "ensh")}, follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _data_dir(logged_in_client) -> Path:
    return Path(logged_in_client.app.state.config["paths"]["data"])


def _crash(logged_in_client, sid) -> Path:
    run_log = _data_dir(logged_in_client) / "runs" / str(sid) / "20261128-120000.log"
    with LogWriter(run_log) as log:
        log.write("Internal Error: user groups passwords must be unique", source="console")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.transition(sid, State.STARTING)
    runtime.transition(sid, State.CRASHED, last_exit_code=4294967295, last_reason=messages.message("exit.game_error"),
                       last_lines=["Internal Error: user groups passwords must be unique"], run_log=str(run_log))
    return run_log


def test_the_page_of_a_crashed_server_shows_the_reason_and_the_last_lines(logged_in_client, server):
    _crash(logged_in_client, server)
    page = logged_in_client.get(f"/servers/{server}").text
    assert messages.render(messages.message("exit.game_error")) in page
    assert "Internal Error: user groups passwords must be unique" in page
    assert f"/servers/{server}/runs/latest" in page


def test_the_run_log_is_served(logged_in_client, server):
    _crash(logged_in_client, server)
    response = logged_in_client.get(f"/servers/{server}/runs/latest")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/plain")
    assert "Internal Error" in response.text


def test_a_log_path_outside_the_data_folder_is_never_served(logged_in_client, server, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("not for the panel", encoding="utf-8")
    runtime.get_runtime(server, initial=State.STOPPED)
    runtime.update_fields(server, run_log=str(outside))
    assert logged_in_client.get(f"/servers/{server}/runs/latest").status_code == 404


def test_an_active_job_is_shown_with_its_progress_after_a_reload(logged_in_client, server):
    job = jobs.start_job(jobs.create_job(server, "install")["id"])
    jobs.update_progress(job["id"], progress=42, phase="downloading", force=True)
    runtime.get_runtime(server, initial=State.NOT_INSTALLED)
    runtime.transition(server, State.INSTALLING)
    page = logged_in_client.get(f"/servers/{server}").text
    assert 'id="install-progress"' in page and "every 2s" in page and "42%" in page
    controls = logged_in_client.get(f"/servers/{server}/controls").text
    assert 'data-busy="1"' in controls and "Installing" in controls


def test_the_job_log_is_served_for_its_own_server_only(logged_in_client, server, tmp_path):
    job = jobs.create_job(server, "install", log_path=str(_data_dir(logged_in_client) / "jobs" / "1.log"))
    with LogWriter(Path(job["log_path"])) as log:
        log.write("Success! App '2278520' fully installed.", source="steamcmd")
    jobs.finish_job(job["id"], "succeeded", messages.message("job.succeeded.installed"))
    response = logged_in_client.get(f"/servers/{server}/jobs/{job['id']}/log")
    assert response.status_code == 200 and "fully installed" in response.text
    other = logged_in_client.post("/servers", data={"name": "Other", "driver_name": "enshrouded",
                                                    "install_path": str(tmp_path / "o")}, follow_redirects=False)
    other_id = int(other.headers["location"].rsplit("/", 1)[1])
    assert logged_in_client.get(f"/servers/{other_id}/jobs/{job['id']}/log").status_code == 404
    status = logged_in_client.get(f"/servers/{server}/install/status").text
    assert f"/servers/{server}/jobs/{job['id']}/log" in status


def test_the_install_confirmation_no_longer_promises_an_automatic_stop(logged_in_client, server):
    page = logged_in_client.get(f"/servers/{server}").text
    assert "se detendrá automáticamente" not in page
