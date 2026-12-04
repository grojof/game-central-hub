"""Starting an update from the panel (spec panel-updates "Updating is refused when it is not safe",
"Only a verified package is installed", "An update is backed up and runs outside the panel";
change panel-updates D5, tasks 4.1-4.4)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import psutil
import pytest

import database
from core import jobs, messages, updates, version
from core.server_service import Refused
from tests.fakes.fake_github import release_json
from tests.fakes.update_package import package

pytestmark = pytest.mark.integration


@pytest.fixture
def env(db, tmp_path, monkeypatch, fake_github):
    """An installation in tmp (the panel in root/app, its data in root/data) running as the service,
    with version 1.2.0 installed and 1.3.0 published."""
    root = tmp_path / "gamehub"
    app = root / "app"
    (app / "core").mkdir(parents=True)
    (app / "main.py").write_text("print('1.2.0')\n", encoding="utf-8")
    (app / "core" / "x.py").write_text("x = 1\n", encoding="utf-8")
    (app / "VERSION").write_text("1.2.0\n", encoding="utf-8")
    data = root / "data"
    data.mkdir()
    monkeypatch.setattr(updates, "APP_DIR", app)
    monkeypatch.setattr(updates, "SERVICE_CHECK", lambda: True)
    monkeypatch.setattr(updates, "FREE_SPACE", lambda path: 10 * 1024 ** 3)
    monkeypatch.setattr(version, "installed", lambda *a: version.Version(number="1.2.0", release=True))
    launched = []

    def launch(command, cwd, console_log):
        launched.append({"command": command, "cwd": str(cwd), "console_log": str(console_log)})
        me = psutil.Process()
        return type("Info", (), {"pid": me.pid, "create_time": me.create_time(), "exe": me.exe(), "handle": None})()

    monkeypatch.setattr(updates, "LAUNCH", launch)
    zipped = package("1.3.0")
    fake_github.serve_release(release_json("1.3.0", package=zipped), zipped)
    cfg = {"paths": {"data": str(data)}, "app": {"port": 9090}}
    return type("Env", (), {"root": root, "app": app, "data": data, "cfg": cfg, "launched": launched,
                            "github": fake_github})()


def _nothing_changed(env):
    assert env.launched == []
    assert not (env.root / "deploy" / "backups").exists() or not list((env.root / "deploy" / "backups").iterdir())
    assert not (env.data / "update-result.json").exists()


def _refused(env, key):
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.status == 409
    assert excinfo.value.message["key"] == key
    return excinfo.value


# --- 4.1: refusals ------------------------------------------------------------------------------

def test_refused_while_an_install_runs(env):
    # Scenario: Install running
    sid = database.create_instance_sync("S", "generic", str(env.root / "s"))
    job = jobs.create_job(sid, "install")
    refused = _refused(env, "update.refused.job")
    assert str(job["id"]) in messages.render(refused.message)
    _nothing_changed(env)


def test_refused_while_another_update_runs(env):
    # Scenario: Pressed twice (the first one's updater is still running)
    me = psutil.Process()
    (env.data / "update-result.json").write_text(json.dumps({
        "status": "running", "from": "1.2.0", "to": "1.3.0",
        "updater": {"pid": me.pid, "create_time": me.create_time(), "exe": me.exe()}}), encoding="utf-8")
    _refused(env, "update.refused.running")
    assert env.launched == []


def test_a_stale_running_result_does_not_block(env):
    (env.data / "update-result.json").write_text(json.dumps({
        "status": "running", "from": "1.1.0", "to": "1.2.0",
        "updater": {"pid": 999999, "create_time": 1.0, "exe": "C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"}}),
        encoding="utf-8")
    assert updates.in_progress(env.cfg) is None
    updates.start_update(env.cfg)
    assert len(env.launched) == 1


def test_refused_without_a_newer_release(env):
    zipped = package("1.2.0")
    env.github.serve_release(release_json("1.2.0", package=zipped), zipped)
    _refused(env, "update.refused.no_release")
    _nothing_changed(env)


def test_refused_when_the_check_fails(env):
    env.github.error = OSError("no route to host")
    refused = _refused(env, "update.check_failed")
    assert "no route to host" in messages.render(refused.message)
    _nothing_changed(env)


def test_refused_when_not_running_as_the_service(env, monkeypatch):
    monkeypatch.setattr(updates, "SERVICE_CHECK", lambda: False)
    _refused(env, "update.refused.not_service")
    _nothing_changed(env)


def test_refused_without_enough_disk_space(env, monkeypatch):
    monkeypatch.setattr(updates, "FREE_SPACE", lambda path: 10)
    _refused(env, "update.refused.disk")
    _nothing_changed(env)


# --- 4.2: download and verification --------------------------------------------------------------

def _serve(env, zipped: bytes, release: dict | None = None, final_url: str | None = None):
    env.github.serve_release(release or release_json("1.3.0", package=zipped), zipped, final_url)


def _updates_folder(env) -> Path:
    return env.root / "deploy" / "updates"


def test_a_package_that_matches_its_digest_is_used(env):
    updates.start_update(env.cfg)
    assert (_updates_folder(env) / "game-central-hub-1.3.0.zip").exists()
    staging = _updates_folder(env) / "staging-1.3.0"
    assert (staging / "setup" / "update-panel.ps1").exists() and (staging / "VERSION").read_text() == "1.3.0"
    assert len(env.launched) == 1


def test_an_altered_package_is_deleted_and_nothing_changes(env):
    # Scenario: Package altered (served bytes differ from the published digest, same size)
    published = package("1.3.0")
    altered = bytearray(published)
    altered[-1] ^= 0xFF
    _serve(env, bytes(altered), release_json("1.3.0", package=published))
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.digest"
    assert list(_updates_folder(env).glob("*.zip*")) == []
    _nothing_changed(env)


def test_a_package_larger_than_published_is_cut_off_and_refused(env):
    published = package("1.3.0")
    _serve(env, published + b"x" * (2 * 1024 * 1024), release_json("1.3.0", package=published))
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.size"
    assert list(_updates_folder(env).glob("*.zip*")) == []
    _nothing_changed(env)


@pytest.mark.parametrize("final_url", ["https://evil.example.com/pkg.zip", "http://objects.githubusercontent.com/x",
                                       "https://github.com.evil.example/x"])
def test_a_redirect_away_from_github_over_https_is_refused(env, final_url):
    _serve(env, package("1.3.0"), final_url=final_url)
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.source"
    _nothing_changed(env)


def test_an_asset_url_off_github_is_never_requested(env):
    zipped = package("1.3.0")
    release = release_json("1.3.0", package=zipped)
    release["assets"][0]["browser_download_url"] = "https://evil.example.com/game-central-hub-1.3.0.zip"
    env.github.serve_release(release)
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.source"
    assert all("evil" not in url for url, _ in env.github.requests)


@pytest.mark.parametrize("entry", ["../../Windows/evil.dll", "..\\..\\Windows\\evil.dll", "/abs/evil.dll",
                                   "C:/Windows/evil.dll", "setup/../../evil.dll"])
def test_an_entry_outside_the_folder_is_refused_before_anything_is_written(env, entry):
    # Scenario: Entry outside the folder
    _serve(env, package("1.3.0", extra={entry: "evil"}))
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.unsafe_entry"
    assert not (_updates_folder(env) / "staging-1.3.0").exists()
    assert not (env.root / "evil.dll").exists() and not (env.root.parent / "evil.dll").exists()
    assert list(_updates_folder(env).glob("*.zip")) == []
    _nothing_changed(env)


@pytest.mark.parametrize("dropped", ["setup/update-panel.ps1", "setup/setup-server.ps1", "VERSION"])
def test_an_incomplete_package_is_refused(env, dropped):
    _serve(env, package("1.3.0", drop=(dropped,)))
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.incomplete"
    assert dropped in messages.render(excinfo.value.message)
    _nothing_changed(env)


def test_a_package_of_another_version_is_refused(env):
    _serve(env, package("1.3.0", version_text="1.2.9"))
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.version"
    _nothing_changed(env)


# --- 4.3: the backup ----------------------------------------------------------------------------

import sqlite3
import zipfile


def _entries(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        return zf.namelist()


def test_the_backup_has_app_and_data_in_the_deploy_tools_layout(env):
    (env.app / ".venv" / "Scripts").mkdir(parents=True)
    (env.app / ".venv" / "Scripts" / "python.exe").write_text("x", encoding="utf-8")
    (env.app / "core" / "__pycache__").mkdir()
    (env.app / "core" / "__pycache__" / "x.cpython-314.pyc").write_text("x", encoding="utf-8")
    (env.data / "runs").mkdir()
    (env.data / "runs" / "1.log").write_text("log", encoding="utf-8")
    copy = updates.backup(env.app, env.data, env.root)
    assert copy.parent == env.root / "deploy" / "backups" and copy.name.startswith("app-") and copy.suffix == ".zip"
    names = set(_entries(copy))
    assert {"app/main.py", "app/core/x.py", "app/VERSION", "data/runs/1.log"} <= names
    assert not any(".venv" in n or "__pycache__" in n for n in names)


def test_the_database_is_copied_consistently_while_the_panel_has_it_open(db, tmp_path):
    root = tmp_path / "gamehub"
    (root / "app").mkdir(parents=True)
    # The running panel holds hub.db open (WAL): its last writes are still in hub.db-wal, which a
    # plain copy of hub.db would miss.
    panel = sqlite3.connect(db)
    panel.execute("PRAGMA wal_autocheckpoint=0")
    panel.execute("INSERT INTO server_instances (name, driver_name, install_path) VALUES ('Kept', 'generic', 'C:/kept')")
    panel.commit()
    sid = panel.execute("SELECT id FROM server_instances WHERE name = 'Kept'").fetchone()[0]
    try:
        copy = updates.backup(root / "app", db.parent, root)
    finally:
        panel.close()
    assert "data/hub.db" in _entries(copy)
    assert not any(n.endswith(("-wal", "-shm")) for n in _entries(copy))
    with zipfile.ZipFile(copy) as zf:
        restored = tmp_path / "restored.db"
        restored.write_bytes(zf.read("data/hub.db"))
    conn = sqlite3.connect(restored)
    try:
        assert conn.execute("SELECT name FROM server_instances WHERE id = ?", (sid,)).fetchone() == ("Kept",)
    finally:
        conn.close()


def test_only_the_newest_five_backups_are_kept(env):
    folder = env.root / "deploy" / "backups"
    folder.mkdir(parents=True)
    for day in range(1, 7):
        (folder / f"app-202611{day:02d}_100000.zip").write_bytes(b"old")
    updates.backup(env.app, env.data, env.root)
    kept = sorted(p.name for p in folder.glob("app-*.zip"))
    assert len(kept) == 5
    assert "app-20261101_100000.zip" not in kept and "app-20261102_100000.zip" not in kept


# --- 4.4: starting the updater ------------------------------------------------------------------

def test_the_updater_is_started_with_the_exact_command_and_the_result_is_running(env):
    result = updates.start_update(env.cfg)
    (call,) = env.launched
    staging = env.root / "deploy" / "updates" / "staging-1.3.0"
    backup = Path(result["backup"])
    result_path = env.data / "update-result.json"
    assert call["command"] == [
        str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"),
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(staging / "setup" / "update-panel.ps1"),
        "-Package", str(staging), "-Backup", str(backup), "-InstallRoot", str(env.root), "-AppDir", str(env.app),
        "-ServiceName", "gamehub_service", "-ResultFile", str(result_path), "-From", "1.2.0", "-Port", "9090"]
    assert call["cwd"] == str(staging)
    assert Path(call["console_log"]).parent == env.root / "logs" and Path(call["console_log"]).name.startswith("update-")
    assert backup.exists() and backup.parent == env.root / "deploy" / "backups"
    stored = json.loads(result_path.read_text(encoding="utf-8"))
    assert stored == result
    assert stored["status"] == "running" and stored["from"] == "1.2.0" and stored["to"] == "1.3.0"
    me = psutil.Process()
    assert stored["updater"] == {"pid": me.pid, "create_time": me.create_time(), "exe": me.exe()}
    assert updates.in_progress(env.cfg) == stored


def test_a_development_build_updates_from_development(env, monkeypatch):
    monkeypatch.setattr(version, "installed", lambda *a: version.Version(number=None, release=False, stamp="x"))
    result = updates.start_update(env.cfg)
    assert result["from"] == "development"
    command = env.launched[0]["command"]
    assert command[command.index("-From") + 1] == "development"


def test_a_launch_that_fails_leaves_no_running_result(env, monkeypatch):
    def broken(command, cwd, console_log):
        raise OSError("breakaway and WMI both refused")

    monkeypatch.setattr(updates, "LAUNCH", broken)
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.status == 500 and excinfo.value.message["key"] == "update.refused.launch"
    assert "deploy.bat" in messages.render(excinfo.value.message)
    assert not (env.data / "update-result.json").exists()
    assert updates.in_progress(env.cfg) is None


def test_two_presses_at_the_same_time_start_one_update(env, monkeypatch):
    # Scenario: Pressed twice. The first press is held halfway (in the disk check) until the second
    # has finished trying: only the lock can refuse the second one then.
    import threading
    first_inside, second_done = threading.Event(), threading.Event()

    def free_space(path):
        if not first_inside.is_set():
            first_inside.set()
            second_done.wait(30)
        return 10 * 1024 ** 3

    monkeypatch.setattr(updates, "FREE_SPACE", free_space)
    outcomes = {}

    def press(name):
        try:
            updates.start_update(env.cfg)
            outcomes[name] = "started"
        except Refused as exc:
            outcomes[name] = exc.message["key"]

    first = threading.Thread(target=press, args=("first",))
    first.start()
    assert first_inside.wait(30)
    press("second")
    second_done.set()
    first.join(timeout=60)
    assert outcomes == {"first": "started", "second": "update.refused.running"}
    assert len(env.launched) == 1


# --- An update never goes back to an older database (change update-safety D1, task 1.1) -----------

def test_the_installed_revision_is_the_databases(env):
    assert database.current_revision() == database.SCHEMA_HEAD


def test_the_newest_revision_of_a_package_is_read_as_text(tmp_path):
    folder = tmp_path / "staging" / "migrations" / "versions"
    folder.mkdir(parents=True)
    (folder / "0003_c.py").write_text('revision = "0003"\ndown_revision = "0002"\n', encoding="utf-8")
    (folder / "0010_j.py").write_text("raise SystemExit('never imported')\nrevision = '0010'\n", encoding="utf-8")
    assert updates.package_revision(tmp_path / "staging") == "0010"


def test_the_repositorys_own_migrations_give_the_schema_head():
    repo = Path(database.__file__).resolve().parent
    assert updates.package_revision(repo) == database.SCHEMA_HEAD


def test_a_package_older_than_the_database_is_refused_before_anything_changes(env):
    # Scenario: Older than the installation
    older = f"{int(database.SCHEMA_HEAD) - 1:04d}"
    zipped = package("1.3.0", revision=older)
    env.github.serve_release(release_json("1.3.0", package=zipped), zipped)
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.older_schema"
    assert excinfo.value.message["params"] == {"found": older, "installed": database.SCHEMA_HEAD}
    assert not (env.root / "deploy" / "updates" / "staging-1.3.0").exists()
    assert list((env.root / "deploy" / "updates").glob("*.zip")) == []
    _nothing_changed(env)


def test_a_package_with_the_same_database_goes_ahead(env):
    # Scenario: Same database (the default package carries the code's head)
    updates.start_update(env.cfg)
    assert len(env.launched) == 1


def test_a_package_without_readable_revisions_is_incomplete(env):
    zipped = package("1.3.0", revision="")
    env.github.serve_release(release_json("1.3.0", package=zipped), zipped)
    with pytest.raises(Refused) as excinfo:
        updates.start_update(env.cfg)
    assert excinfo.value.message["key"] == "update.verify.incomplete"
    _nothing_changed(env)
