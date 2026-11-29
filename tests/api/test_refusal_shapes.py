"""One way to refuse an action (spec panel-ui "Refused and failed actions show their reason where
the operator acted", "Outcomes use matching status codes", design D6).

A refused background request (htmx or the page's fetch helper, both send ``HX-Request: true``)
answers with the matching status and an alert that htmx puts in the page's ``#alerts`` region
(``HX-Retarget``/``HX-Reswap``), so the part of the page that asked is never overwritten. A
refused full page shows the error page with a way back to the dashboard.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from markupsafe import escape   # the escaping Jinja applies

import database
from core import i18n, jobs, runtime
from core.runtime import State

BACKGROUND = {"HX-Request": "true"}


def _create(client, name, driver, path):
    response = client.post("/servers", data={"name": name, "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _assert_alert(response, status: int, text: str):
    assert response.status_code == status, response.text
    assert response.headers.get("HX-Retarget") == "#alerts"
    assert response.headers.get("HX-Reswap") == "afterbegin"
    assert 'role="alert"' in response.text
    assert str(escape(text)) in response.text          # the alert escapes the text like any HTML


@pytest.fixture
def generic(logged_in_client, tmp_path):
    install = tmp_path / "generic"
    install.mkdir()
    return _create(logged_in_client, "Generic", "generic", install)


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    install.mkdir()
    return _create(logged_in_client, "Ensh", "enshrouded", install)


def _zip_backup(tmp_path, sid) -> int:
    archive = tmp_path / "b.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("x.txt", "x")
    return database.create_backup_record_sync(sid, "b.zip", str(archive), archive.stat().st_size)


# --- 404: something that does not exist ----------------------------------------------------------

@pytest.mark.parametrize("method, path", [
    ("post", "/servers/999/start"), ("post", "/servers/999/stop"), ("post", "/servers/999/restart"),
    ("post", "/servers/999/install"), ("post", "/servers/999/config"), ("post", "/servers/999/backup"),
    ("delete", "/servers/999"), ("post", "/servers/999/restore/1"), ("post", "/servers/999/backup/import"),
    ("get", "/servers/999/controls"),
])
def test_an_action_on_a_server_that_does_not_exist(logged_in_client, method, path):
    # Scenario: Server that does not exist
    response = getattr(logged_in_client, method)(path, headers=BACKGROUND)
    _assert_alert(response, 404, i18n.t("en", "server.not_found"))


def test_opening_a_server_that_does_not_exist_shows_the_error_page(logged_in_client):
    response = logged_in_client.get("/servers/999")
    assert response.status_code == 404
    assert i18n.t("en", "server.not_found") in response.text
    assert 'href="/"' in response.text and "HX-Retarget" not in response.headers


def test_a_backup_that_does_not_exist(logged_in_client, generic):
    _assert_alert(logged_in_client.post(f"/servers/{generic}/restore/999", headers=BACKGROUND), 404,
                  i18n.t("en", "backup.not_found"))


# --- 409: the state does not allow it -------------------------------------------------------------

def test_restore_refused_while_the_game_runs(logged_in_client, generic, tmp_path):
    # Scenario: Restore refused while the game runs
    bid = _zip_backup(tmp_path, generic)
    runtime.get_runtime(generic, initial=State.STOPPED)
    runtime.transition(generic, State.STARTING)
    runtime.transition(generic, State.RUNNING)
    response = logged_in_client.post(f"/servers/{generic}/restore/{bid}", headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "backup.restore.stop_first"))


def test_restore_refused_in_spanish(logged_in_client, generic, tmp_path):
    bid = _zip_backup(tmp_path, generic)
    runtime.get_runtime(generic, initial=State.STOPPED)
    runtime.transition(generic, State.STARTING)
    runtime.transition(generic, State.RUNNING)
    logged_in_client.cookies.set("lang", "es")
    response = logged_in_client.post(f"/servers/{generic}/restore/{bid}", headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("es", "backup.restore.stop_first"))


def test_cancel_refused_for_a_job_of_manage_py(logged_in_client, ensh):
    # Scenario: Cancel refused
    jobs.create_job(ensh, "install", owner_kind="cli")
    response = logged_in_client.post(f"/servers/{ensh}/install/cancel", headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "job.cancel.not_here"))


def test_delete_refused_while_a_job_runs(logged_in_client, ensh):
    # Scenario: Delete refused
    job = jobs.create_job(ensh, "install")
    response = logged_in_client.delete(f"/servers/{ensh}", headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "job.busy.install", job=job["id"]))
    assert database.get_instance_sync(ensh) is not None


@pytest.mark.parametrize("method, path", [
    ("post", "/servers/{sid}/start"), ("post", "/servers/{sid}/restart"), ("post", "/servers/{sid}/backup"),
    ("post", "/servers/{sid}/install"),
])
def test_actions_refused_while_a_job_runs(logged_in_client, ensh, method, path):
    job = jobs.create_job(ensh, "install")
    response = getattr(logged_in_client, method)(path.format(sid=ensh), headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "job.busy.install", job=job["id"]))


def test_install_of_a_game_without_automatic_install(logged_in_client, generic):
    response = logged_in_client.post(f"/servers/{generic}/install", headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "server.install.not_supported"))


def test_install_without_steamcmd(logged_in_client, ensh):
    response = logged_in_client.post(f"/servers/{ensh}/install", headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "steamcmd.not_detected"))


def test_mods_refused_without_steamcmd(logged_in_client, tmp_path):
    install = tmp_path / "conan"
    install.mkdir()
    sid = _create(logged_in_client, "Conan", "conan_exiles_enhanced", install)
    response = logged_in_client.post(f"/servers/{sid}/mods", json={"mod_id": "123"}, headers=BACKGROUND)
    _assert_alert(response, 409, i18n.t("en", "steamcmd.not_detected"))


# --- 422: invalid input -----------------------------------------------------------------------

def test_an_unknown_kind_of_install(logged_in_client, ensh):
    response = logged_in_client.post(f"/servers/{ensh}/install", data={"kind": "explode"}, headers=BACKGROUND)
    _assert_alert(response, 422, i18n.t("en", "server.install.bad_kind"))


def test_uploading_a_file_that_is_not_a_zip(logged_in_client, generic):
    files = {"file": ("notes.txt", io.BytesIO(b"hello"), "text/plain")}
    response = logged_in_client.post(f"/servers/{generic}/backup/upload", files=files, headers=BACKGROUND)
    _assert_alert(response, 422, i18n.t("en", "backup.upload.not_zip"))


def test_uploading_a_broken_zip(logged_in_client, generic):
    files = {"file": ("b.zip", io.BytesIO(b"PK not really"), "application/zip")}
    response = logged_in_client.post(f"/servers/{generic}/backup/upload", files=files, headers=BACKGROUND)
    _assert_alert(response, 422, i18n.t("en", "backup.upload.corrupt"))


def test_importing_nothing(logged_in_client, generic):
    response = logged_in_client.post(f"/servers/{generic}/backup/import", data={"source": " "}, headers=BACKGROUND)
    _assert_alert(response, 422, i18n.t("en", "backup.import.nothing"))


def test_a_mod_id_that_is_not_a_number(logged_in_client, tmp_path, monkeypatch):
    from routers import servers

    monkeypatch.setattr(servers, "detect_steamcmd",
                        lambda cfg, include_version=False: {"detected": True, "path": str(tmp_path / "steamcmd.exe")})
    install = tmp_path / "conan"
    install.mkdir()
    sid = _create(logged_in_client, "Conan", "conan_exiles_enhanced", install)
    response = logged_in_client.post(f"/servers/{sid}/mods", json={"mod_id": "abc"}, headers=BACKGROUND)
    _assert_alert(response, 422, i18n.t("en", "game.mods.bad_id", id="abc"))


# --- a successful action is never an error -------------------------------------------------------

def test_a_successful_action_answers_without_alert(logged_in_client, generic):
    response = logged_in_client.get(f"/servers/{generic}/controls", headers=BACKGROUND)
    assert response.status_code == 200 and "HX-Retarget" not in response.headers


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_successful_restore_reports_the_files_in_the_reader_language(logged_in_client, generic, tmp_path, lang):
    bid = _zip_backup(tmp_path, generic)
    logged_in_client.cookies.set("lang", lang)
    response = logged_in_client.post(f"/servers/{generic}/restore/{bid}", headers=BACKGROUND)
    assert response.status_code == 200 and "HX-Retarget" not in response.headers
    assert str(escape(i18n.t(lang, "backup.restore.done", count=1))) in response.text
    assert (tmp_path / "generic" / "x.txt").read_text(encoding="utf-8") == "x"
