"""Downloading the game log, the console output, the run log and job logs (spec server-console
"Logs can be downloaded", "Downloads send only the panel's own logs"; design D8)."""

from __future__ import annotations

import ctypes
import os
import re
from datetime import datetime
from pathlib import Path

import pytest
from markupsafe import escape

from core import i18n, jobs, runtime
from core.runtime import State

FILENAME = re.compile(r'attachment; filename="([^"]+)"')


def _create(client, name, driver, path):
    path.mkdir(parents=True, exist_ok=True)
    response = client.post("/servers", data={"name": name, "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _data(client) -> Path:
    return Path(client.app.state.config["paths"]["data"])


def _filename(response) -> str:
    return FILENAME.search(response.headers["content-disposition"]).group(1)


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    sid = _create(logged_in_client, "Valhalla Enshrouded", "enshrouded", install)
    log = install / "logs" / "enshrouded_server.log"
    log.parent.mkdir()
    return sid, log


def test_download_the_game_log(logged_in_client, ensh):
    # Scenario: Download the game log
    sid, log = ensh
    log.write_bytes(b"first\r\nsecond \xff\n" * 5000)
    response = logged_in_client.get(f"/servers/{sid}/console/download", params={"source": "game"})
    assert response.status_code == 200 and response.content == log.read_bytes()
    stamp = datetime.fromtimestamp(log.stat().st_mtime).strftime("%Y%m%d-%H%M")
    assert _filename(response) == f"valhalla-enshrouded-game-log-{stamp}.log"
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["content-type"].startswith("text/plain")


def test_download_the_console_output(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "Servidor caído ñ", "generic", tmp_path / "gen")
    folder = _data(logged_in_client) / "runs" / str(sid)
    folder.mkdir(parents=True)
    console = folder / "20261129-100000.console.log"
    console.write_bytes(b"console line\n")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(console))
    response = logged_in_client.get(f"/servers/{sid}/console/download", params={"source": "console"})
    assert response.content == b"console line\n" and _filename(response).startswith("servidor-caido-n-console-")


def test_a_name_without_letters_falls_back_to_the_server_number(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "★★★", "enshrouded", tmp_path / "stars")
    (tmp_path / "stars" / "logs").mkdir()
    (tmp_path / "stars" / "logs" / "enshrouded_server.log").write_text("x\n", encoding="utf-8")
    response = logged_in_client.get(f"/servers/{sid}/console/download", params={"source": "game"})
    assert _filename(response).startswith(f"server-{sid}-game-log-")


def test_a_log_growing_during_the_download_sends_its_starting_size(logged_in_client, ensh):
    sid, log = ensh
    log.write_bytes(b"a" * 99 + b"\n" * 1 + (b"b" * 99 + b"\n") * 3000)       # 300 KB
    size = log.stat().st_size
    with logged_in_client.stream("GET", f"/servers/{sid}/console/download", params={"source": "game"}) as response:
        body = b""
        for part in response.iter_bytes():
            if not body:
                with open(log, "ab") as handle:                  # the game keeps writing
                    handle.write(b"later\n" * 10_000)
            body += part
    assert len(body) == size and body == log.read_bytes()[:size]


def test_download_the_run_log(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "Runner", "generic", tmp_path / "run")
    folder = _data(logged_in_client) / "runs" / str(sid)
    folder.mkdir(parents=True)
    run_log = folder / "20261129-101500.log"
    run_log.write_text("2026-11-29T10:15:00+01:00 Starting\n", encoding="utf-8")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, run_log=str(run_log))
    shown = logged_in_client.get(f"/servers/{sid}/runs/latest")
    assert shown.status_code == 200 and "content-disposition" not in shown.headers
    assert shown.content == run_log.read_bytes()
    saved = logged_in_client.get(f"/servers/{sid}/runs/latest", params={"download": "1"})
    assert saved.content == run_log.read_bytes() and _filename(saved).startswith("runner-run-")


def _job_with_log(client, sid, text="SteamCMD output\n"):
    job = jobs.create_job(sid, "install", owner_kind="cli")
    folder = _data(client) / "jobs"
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / f"{job['id']}.log"
    log.write_text(text, encoding="utf-8")
    jobs.set_log_path(job["id"], str(log))
    return job, log


def test_download_a_job_log(logged_in_client, tmp_path):
    # Scenario: Download a job log
    sid = _create(logged_in_client, "Installer", "enshrouded", tmp_path / "inst")
    job, log = _job_with_log(logged_in_client, sid)
    response = logged_in_client.get(f"/servers/{sid}/jobs/{job['id']}/log", params={"download": "1"})
    assert response.content == log.read_bytes() and _filename(response).startswith(f"installer-job-{job['id']}-")


def test_a_missing_log_says_when_it_appears(logged_in_client, tmp_path):
    # Scenario: Missing log
    sid = _create(logged_in_client, "Fresh", "generic", tmp_path / "fresh")
    response = logged_in_client.get(f"/servers/{sid}/console/download", params={"source": "console"})
    assert response.status_code == 404
    assert str(escape(i18n.t("en", "console.not_yet"))) in response.text


def test_another_servers_job_is_not_sent(logged_in_client, tmp_path):
    # Scenario: Another server's job
    owner = _create(logged_in_client, "Owner", "enshrouded", tmp_path / "owner")
    other = _create(logged_in_client, "Other", "enshrouded", tmp_path / "other")
    job, _ = _job_with_log(logged_in_client, owner, "secret owner output\n")
    for params in ({}, {"download": "1"}):
        response = logged_in_client.get(f"/servers/{other}/jobs/{job['id']}/log", params=params)
        assert response.status_code == 404 and "secret owner output" not in response.text


def test_a_file_outside_the_panels_folders_is_never_sent(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "Sneaky", "generic", tmp_path / "sneaky")
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("not a log of this server\n", encoding="utf-8")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(outside), run_log=str(outside))
    for url, params in ((f"/servers/{sid}/console/download", {"source": "console"}),
                        (f"/servers/{sid}/runs/latest", {"download": "1"}),
                        (f"/servers/{sid}/runs/latest", {})):
        response = logged_in_client.get(url, params=params)
        assert response.status_code == 404 and "not a log of this server" not in response.text
        assert str(outside) not in response.text


def test_a_link_out_of_the_runs_folder_is_never_sent(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "Linked", "generic", tmp_path / "linked")
    outside = tmp_path / "target.txt"
    outside.write_text("followed the link\n", encoding="utf-8")
    folder = _data(logged_in_client) / "runs" / str(sid)
    folder.mkdir(parents=True)
    link = folder / "20261129-100000.console.log"
    try:
        os.symlink(outside, link)
    except OSError:
        pytest.skip("this account cannot create symbolic links (needs Developer Mode or admin)")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(link))
    response = logged_in_client.get(f"/servers/{sid}/console/download", params={"source": "console"})
    assert response.status_code == 404 and "followed the link" not in response.text


def test_a_log_the_game_keeps_locked_is_refused_with_the_reason(logged_in_client, ensh):
    sid, log = ensh
    log.write_text("busy\n", encoding="utf-8")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    generic_write, open_existing, no_sharing = 0x40000000, 3, 0
    handle = kernel32.CreateFileW(str(log), generic_write, no_sharing, None, open_existing, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value)
    try:
        response = logged_in_client.get(f"/servers/{sid}/console/download", params={"source": "game"},
                                        headers={"HX-Request": "true"})
        assert response.status_code == 409
        assert str(escape(i18n.t("en", "console.locked"))) in response.text
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def test_the_page_offers_each_download(logged_in_client, ensh):
    sid, _ = ensh
    job, _ = _job_with_log(logged_in_client, sid)
    jobs.start_job(job["id"])
    jobs.finish_job(job["id"], "failed", {"key": "job.cancel.requested", "params": {}})
    folder = _data(logged_in_client) / "runs" / str(sid)
    folder.mkdir(parents=True)
    (folder / "20261129-100000.log").write_text("run\n", encoding="utf-8")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, run_log=str(folder / "20261129-100000.log"))
    runtime.transition(sid, State.STARTING)
    runtime.transition(sid, State.CRASHED, last_reason={"key": "exit.ended_while_panel_down", "params": {}})
    page = logged_in_client.get(f"/servers/{sid}").text
    assert f'href="/servers/{sid}/console/download"' in page                       # console toolbar
    assert f'href="/servers/{sid}/runs/latest?download=1"' in page                 # crash report
    assert f'href="/servers/{sid}/jobs/{job["id"]}/log?download=1"' in page         # job result
