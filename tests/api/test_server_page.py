"""The server page shows the stored state, the job and the last crash, and serves its logs safely
(task 8.4)."""

from __future__ import annotations

import json
import re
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
    assert 'id="install-progress"' in page and "42%" in page
    # The page's live stream updates the box; it does not poll by itself (design D3 of panel-live).
    assert "every 2s" not in page and f"/servers/{server}/events" in page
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
    from core import i18n

    for lang in ("en", "es"):
        logged_in_client.cookies.set("lang", lang)
        page = logged_in_client.get(f"/servers/{server}").text
        block = re.search(r'<script type="application/json" id="i18n">(.*?)</script>', page, re.S).group(1)
        confirm = i18n.t(lang, "js.install.confirm")
        assert json.loads(block)["js.install.confirm"] == confirm   # what the page script asks with
        assert "autom" not in confirm.lower()       # it no longer says the server stops by itself


def test_one_stored_result_is_shown_in_each_reader_language(logged_in_client, server):
    # Spec panel-i18n "One result, two languages": the job result is stored as key + params.
    job = jobs.create_job(server, "install")
    jobs.finish_job(job["id"], "failed", messages.message("job.failed.missing_configuration", app_id=2278520))
    english = messages.render(jobs.get_job(job["id"])["result"], "en")
    spanish = messages.render(jobs.get_job(job["id"])["result"], "es")
    assert english != spanish and "2278520" in english and "2278520" in spanish
    logged_in_client.cookies.set("lang", "en")
    assert english in logged_in_client.get(f"/servers/{server}/install/status").text
    logged_in_client.cookies.set("lang", "es")
    assert spanish in logged_in_client.get(f"/servers/{server}/install/status").text
    assert spanish in logged_in_client.get(f"/servers/{server}").text


def test_a_crash_reason_in_spanish_keeps_the_game_lines_as_printed(logged_in_client, server):
    # Spec panel-i18n "Game output is shown as produced"
    _crash(logged_in_client, server)
    logged_in_client.cookies.set("lang", "es")
    page = logged_in_client.get(f"/servers/{server}").text
    assert messages.render(messages.message("exit.game_error"), "es") in page
    assert "Internal Error: user groups passwords must be unique" in page


def test_the_configuration_tab_and_the_add_page_show_driver_texts_in_spanish(logged_in_client, server):
    # Spec panel-i18n "Configuration tab in Spanish"
    logged_in_client.cookies.set("lang", "es")
    page = logged_in_client.get(f"/servers/{server}").text
    assert "Contraseña del grupo Admin" in page and "Personalizada (usa gameSettings del JSON)" in page
    assert "Admin group password" not in page
    add = logged_in_client.get("/servers/add").text
    assert "Genérico / personalizado" in add and "RPG de supervivencia y construcción" in add


def test_the_dashboard_card_shows_figures_only_while_running(logged_in_client, server, monkeypatch):
    # Scenarios: Running server / Stopped server (the figures come from core.process_stats)
    from core import process_stats

    seen = []
    monkeypatch.setattr(process_stats, "figures",
                        lambda row: seen.append(row["state"]) or ({"cpu_percent": 42.0, "memory_bytes": 3 * 1024 ** 3}
                                                                  if row["state"] == "running" else None))
    logged_in_client.cookies.set("lang", "es")
    runtime.get_runtime(server, initial=State.STOPPED)
    stopped = logged_in_client.get(f"/api/stats/{server}").text
    assert "42" not in stopped and 'data-status="stopped"' in stopped
    runtime.transition(server, State.STARTING)
    runtime.transition(server, State.RUNNING)
    running = logged_in_client.get(f"/api/stats/{server}").text
    assert "42\xa0%" in running and "3,0 GB" in running          # Spanish formatting
    assert "42\xa0%" in logged_in_client.get("/").text
