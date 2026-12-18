"""Database schema versioning and in-place upgrades with Alembic (spec panel-database, design D1/D2)."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import database

REPO_MIGRATIONS = Path(database.__file__).resolve().parent / "migrations"

# The schema every panel before versioning created (database.py up to change 1), verbatim.
SCHEMA_BEFORE_VERSIONING = """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        hashed_password TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS server_instances (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        driver_name TEXT NOT NULL,
        install_path TEXT NOT NULL,
        config_json TEXT DEFAULT '{}',
        auto_restart INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS backups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        server_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        path TEXT NOT NULL,
        size_bytes INTEGER DEFAULT 0,
        is_auto INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (server_id) REFERENCES server_instances(id)
    );
"""

BROKEN_REVISION = '''"""broken on purpose (test only)"""
from alembic import op

revision = "9999"
down_revision = "{head}"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE TABLE half_done (x INTEGER)")
    op.execute("INSERT INTO no_such_table VALUES (1)")


def downgrade():
    pass
'''


def _old_database(path: Path) -> Path:
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA_BEFORE_VERSIONING)
        conn.execute("INSERT INTO users (username, hashed_password) VALUES ('admin', 'hash')")
        conn.execute("INSERT INTO server_instances (name, driver_name, install_path, config_json) "
                     "VALUES ('Ensh', 'enshrouded', 'C:/gamehub/gameservers/ensh', '{\"a\": 1}')")
        conn.execute("INSERT INTO backups (server_id, filename, path, size_bytes) VALUES (1, 'b.zip', 'C:/b.zip', 10)")
        conn.commit()
    return path


# The columns of the pre-versioning schema: later revisions add columns, never change these.
ORIGINAL_COLUMNS = {
    "users": "id, username, hashed_password, created_at",
    "server_instances": "id, name, driver_name, install_path, config_json, auto_restart, created_at",
    "backups": "id, server_id, filename, path, size_bytes, is_auto, created_at",
}


def _rows(path: Path) -> dict[str, list[tuple]]:
    with closing(sqlite3.connect(path)) as conn:
        return {t: conn.execute(f"SELECT {columns} FROM {t} ORDER BY id").fetchall()
                for t, columns in ORIGINAL_COLUMNS.items()}


def _revision(path: Path) -> str | None:
    with closing(sqlite3.connect(path)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "alembic_version" not in tables:
            return None
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        return row[0] if row else None


def _objects(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _scripts_with_broken_revision(tmp_path: Path) -> Path:
    scripts = tmp_path / "migrations"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / "versions" / "9999_broken.py").write_text(BROKEN_REVISION.format(head=database.SCHEMA_HEAD), encoding="utf-8")
    return scripts


def test_a_database_from_before_versioning_is_recognised_and_upgraded(tmp_path):
    # Scenario: Database from before versioning
    db = _old_database(tmp_path / "hub.db")
    assert _revision(db) is None
    applied = database.migrate(db)
    assert applied[0] == "0002" and applied[-1] == database.SCHEMA_HEAD
    assert _revision(db) == database.SCHEMA_HEAD


def test_an_existing_installation_keeps_every_record_and_gets_a_backup_copy(tmp_path):
    # Scenario: Upgrade an existing installation
    db = _old_database(tmp_path / "hub.db")
    before = _rows(db)
    database.migrate(db)
    # Every record is kept; the one value a migration changes on purpose is auto_restart, turned
    # on for every server by 0006 (change unattended-servers).
    restarted = {**before, "server_instances": [row[:5] + (1,) + row[6:] for row in before["server_instances"]]}
    assert _rows(db) == restarted
    assert {"server_runtime", "jobs", "jobs_one_active"} <= _objects(db)
    # The copy is taken before anything is written, stamping included: restoring it gives back
    # exactly the file the old panel used (schema 0001, no revision table).
    backup = tmp_path / "hub.db.0001.bak"
    assert backup.exists() and _rows(backup) == before and _revision(backup) is None
    assert "server_runtime" not in _objects(backup)


def test_a_new_database_is_created_at_the_head_without_a_backup(tmp_path):
    db = tmp_path / "data" / "hub.db"
    database.migrate(db)
    assert _revision(db) == database.SCHEMA_HEAD
    assert {"users", "server_instances", "backups", "server_runtime", "jobs"} <= _objects(db)
    assert not list(db.parent.glob("*.bak"))


def test_a_current_database_runs_no_step(tmp_path):
    # Scenario: Current database
    db = tmp_path / "hub.db"
    database.migrate(db)
    digest = _sha(db)
    assert database.migrate(db) == []
    assert _sha(db) == digest
    assert len(list(tmp_path.glob("*.bak"))) == 0


def test_a_failing_step_leaves_the_previous_revision_and_data(tmp_path):
    # Scenario: Upgrade step fails (its second statement fails after the first one ran)
    db = _old_database(tmp_path / "hub.db")
    database.migrate(db)
    before = _rows(db)
    with pytest.raises(database.DatabaseUpgradeError) as excinfo:
        database.migrate(db, script_location=_scripts_with_broken_revision(tmp_path))
    message = str(excinfo.value)
    assert "could not be upgraded" in message and "previous panel version still works" in message
    assert _revision(db) == database.SCHEMA_HEAD
    assert "half_done" not in _objects(db), "the first statement of the failed step was not rolled back"
    assert _rows(db) == before


def test_a_database_from_a_newer_panel_is_refused_and_not_touched(tmp_path):
    # Scenario: Rolled-back panel
    db = tmp_path / "hub.db"
    database.migrate(db)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE alembic_version SET version_num = '9999'")
        conn.commit()
    digest = _sha(db)
    with pytest.raises(database.DatabaseVersionError) as excinfo:
        database.migrate(db)
    assert "newer version of the panel" in str(excinfo.value)
    assert _sha(db) == digest
    assert not list(tmp_path.glob("*.bak"))


def test_only_one_active_job_per_server_is_possible(tmp_path):
    db = tmp_path / "hub.db"
    database.migrate(db)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO server_instances (name, driver_name, install_path) VALUES ('a', 'generic', 'x')")
        insert = "INSERT INTO jobs (server_id, kind, status, created_at) VALUES (1, 'install', ?, '2026-01-01')"
        conn.execute(insert, ("running",))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("queued",))
        conn.execute(insert, ("failed",))  # finished jobs do not count
        conn.commit()


def test_connections_enforce_foreign_keys(db):
    with pytest.raises(database.IntegrityError, match="FOREIGN KEY"):
        asyncio.run(database.create_backup_record(999, "x.zip", "C:/x.zip", 1))


def test_public_functions_keep_their_results(db):
    async def scenario():
        uid = await database.create_user("admin", "hash")
        sid = await database.create_instance("Ensh", "enshrouded", "C:/g/ensh", '{"a": 1}')
        await database.update_instance_config(sid, '{"a": 2}')
        bid = await database.create_backup_record(sid, "b.zip", "C:/b.zip", 10)
        return uid, sid, bid, await database.get_user_by_username("admin"), await database.get_instance(sid), \
            await database.list_instances(), await database.list_backups(sid), await database.get_backup(bid)

    uid, sid, bid, user, inst, instances, backups, backup = asyncio.run(scenario())
    assert user["id"] == uid and user["hashed_password"] == "hash" and user["created_at"]
    assert inst["name"] == "Ensh" and inst["config_json"] == '{"a": 2}' and inst["auto_restart"] == 1
    assert [i["id"] for i in instances] == [sid]
    assert backups == [backup] and backup["size_bytes"] == 10 and backup["is_auto"] == 0
    asyncio.run(database.delete_instance(sid))
    assert asyncio.run(database.get_instance(sid)) is None
    assert asyncio.run(database.list_backups(sid)) == []


def test_schema_head_matches_the_newest_migration():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    cfg.set_main_option("script_location", str(REPO_MIGRATIONS))
    assert ScriptDirectory.from_config(cfg).get_current_head() == database.SCHEMA_HEAD


def test_migrations_match_the_schema_the_code_queries(tmp_path):
    # The frozen migrations and core/db_schema.py must describe the same tables and columns.
    from sqlalchemy import create_engine, inspect

    from core.db_schema import metadata

    db = tmp_path / "hub.db"
    database.migrate(db)
    engine = create_engine(f"sqlite:///{db}")
    try:
        actual = inspect(engine)
        for table in metadata.sorted_tables:
            assert {c["name"] for c in actual.get_columns(table.name)} == {c.name for c in table.columns}, table.name
        assert {i["name"] for i in actual.get_indexes("jobs")} >= {"jobs_one_active", "jobs_by_server"}
    finally:
        engine.dispose()


def test_init_db_migrates(tmp_path, monkeypatch):
    db = _old_database(tmp_path / "hub.db")
    monkeypatch.setattr(database, "_db_path", database._db_path)
    asyncio.run(database.init_db(str(db)))
    assert _revision(db) == database.SCHEMA_HEAD


# --- 0003: user language, mandatory password change, session version (change panel-foundation) --

def _database_at_0002(tmp_path: Path) -> Path:
    """A database at revision 0002 (the previous release) with one user, made with the frozen scripts."""
    scripts = tmp_path / "migrations-0002"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    for later in (scripts / "versions").glob("*.py"):
        if later.name[:4] > "0002":
            later.unlink()
    db = tmp_path / "hub.db"
    database.migrate(db, script_location=scripts)
    assert _revision(db) == "0002"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO users (username, hashed_password) VALUES ('admin', 'the-hash')")
        conn.commit()
    return db


def test_0003_adds_the_user_columns_and_keeps_the_users(tmp_path):
    db = _database_at_0002(tmp_path)
    applied = database.migrate(db)
    assert applied[0] == "0003" and applied[-1] == database.SCHEMA_HEAD
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        row = dict(conn.execute("SELECT * FROM users").fetchone())
    assert row["username"] == "admin" and row["hashed_password"] == "the-hash"
    assert row["language"] is None and row["must_change_password"] == 0 and row["session_version"] == 0
    assert (tmp_path / "hub.db.0002.bak").exists(), "the previous version is kept before upgrading"


def test_user_language_password_flag_and_session_version(db):
    uid = database.create_user_sync("admin", "h1")
    user = database.get_user_by_id_sync(uid)
    assert user["language"] is None and user["must_change_password"] == 0 and user["session_version"] == 0
    database.set_user_language_sync(uid, "es")
    database.set_must_change_password_sync(uid, True)
    user = database.get_user_by_id_sync(uid)
    assert user["language"] == "es" and user["must_change_password"] == 1
    # Changing the password clears the flag and ends the other sessions (design D10, D11).
    assert database.change_user_password_sync(uid, "h2") == 1
    user = database.get_user_by_id_sync(uid)
    assert user["hashed_password"] == "h2" and user["must_change_password"] == 0 and user["session_version"] == 1
    assert database.change_user_password_sync(uid, "h3") == 2


# --- 0004: the operator confirmed the ports of a server (change panel-design-system) -----------

def test_0004_adds_the_ports_confirmation_and_keeps_the_servers(tmp_path):
    scripts = tmp_path / "migrations-0003"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    for later in (scripts / "versions").glob("*.py"):
        if later.name[:4] > "0003":
            later.unlink()
    db = tmp_path / "hub.db"
    database.migrate(db, script_location=scripts)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO server_instances (name, driver_name, install_path) VALUES ('S', 'generic', 'C:/s')")
        conn.commit()
    assert database.migrate(db)[0] == "0004"
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        row = dict(conn.execute("SELECT * FROM server_instances").fetchone())
    assert row["name"] == "S" and row["ports_confirmed_at"] is None
    assert (tmp_path / "hub.db.0003.bak").exists()


def test_confirming_the_ports_is_recorded(db):
    sid = database.create_instance_sync("S", "generic", "C:/s")
    database.confirm_ports_sync(sid)
    assert database.get_instance_sync(sid)["ports_confirmed_at"]


# --- 0005: a notice about the server's last start, e.g. the firewall (change game-firewall-and-repair)

def test_0005_adds_the_runtime_notice_and_keeps_the_states(tmp_path):
    scripts = tmp_path / "migrations-0004"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    for later in (scripts / "versions").glob("*.py"):
        if later.name[:4] > "0004":
            later.unlink()
    db = tmp_path / "hub.db"
    database.migrate(db, script_location=scripts)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO server_instances (id, name, driver_name, install_path) VALUES (1, 'S', 'generic', 'C:/s')")
        conn.execute("INSERT INTO server_runtime (server_id, state, updated_at) VALUES (1, 'stopped', '2026-11-29T10:00:00')")
        conn.commit()
    assert database.migrate(db)[0] == "0005"
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        row = dict(conn.execute("SELECT * FROM server_runtime").fetchone())
    assert row["state"] == "stopped" and row["notice"] is None
    assert (tmp_path / "hub.db.0004.bak").exists()


# --- 0006: automatic restart on by default, nightly maintenance (change unattended-servers D7) ---

def test_0006_adds_the_maintenance_settings_and_turns_automatic_restart_on(tmp_path):
    scripts = tmp_path / "migrations-0005"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    for later in (scripts / "versions").glob("*.py"):
        if later.name[:4] > "0005":
            later.unlink()
    db = tmp_path / "hub.db"
    database.migrate(db, script_location=scripts)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO server_instances (id, name, driver_name, install_path) VALUES (1, 'S', 'generic', 'C:/s')")
        conn.execute("INSERT INTO server_runtime (server_id, state, updated_at) VALUES (1, 'running', '2026-11-29T10:00:00')")
        conn.execute("INSERT INTO backups (server_id, filename, path) VALUES (1, 'b.zip', 'C:/b.zip')")
        conn.commit()
    assert database.migrate(db)[0] == "0006"
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        server = dict(conn.execute("SELECT * FROM server_instances").fetchone())
        run = dict(conn.execute("SELECT * FROM server_runtime").fetchone())
        backup = dict(conn.execute("SELECT * FROM backups").fetchone())
        conn.execute("INSERT INTO server_instances (name, driver_name, install_path) VALUES ('New', 'generic', 'C:/n')")
        new = dict(conn.execute("SELECT * FROM server_instances WHERE name = 'New'").fetchone())
    assert server["name"] == "S" and server["auto_restart"] == 1
    assert server["maintenance_enabled"] == 1 and server["maintenance_time"] == "05:00"
    assert server["keep_auto_backups"] == 7
    assert server["last_maintenance_at"] is None and server["last_maintenance_result"] is None
    assert new["maintenance_enabled"] == 1 and new["maintenance_time"] == "05:00"   # auto_restart: by the panel
    assert run["state"] == "running" and run["restart_note"] is None
    assert backup["filename"] == "b.zip" and backup["is_auto"] == 0
    assert (tmp_path / "hub.db.0005.bak").exists()


def test_a_new_server_gets_automatic_restart_and_the_nightly_maintenance(db):
    sid = database.create_instance_sync("S", "generic", "C:/s")
    inst = database.get_instance_sync(sid)
    assert inst["auto_restart"] == 1 and inst["maintenance_enabled"] == 1
    assert inst["maintenance_time"] == "05:00" and inst["keep_auto_backups"] == 7


def test_the_restart_note_is_a_stored_message(db):
    from core import messages, runtime
    from core.runtime import State
    sid = database.create_instance_sync("S", "generic", "C:/s")
    runtime.get_runtime(sid, initial=State.STOPPED)
    note = messages.message("exit.launch_failed", detail="any stored message")
    runtime.update_fields(sid, restart_note=note)
    assert runtime.get_runtime(sid, initial=State.STOPPED)["restart_note"] == note
    runtime.update_fields(sid, restart_note=None)
    assert runtime.get_runtime(sid, initial=State.STOPPED)["restart_note"] is None


# --- 0007: game update check results and the maintenance's game updates (change game-updates-and-disk D2)

def test_0007_adds_the_game_update_columns_and_keeps_the_servers(tmp_path):
    scripts = tmp_path / "migrations-0006"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    for later in (scripts / "versions").glob("*.py"):
        if later.name[:4] > "0006":
            later.unlink()
    db = tmp_path / "hub.db"
    database.migrate(db, script_location=scripts)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO server_instances (id, name, driver_name, install_path) VALUES (1, 'E', 'enshrouded', 'C:/e')")
        conn.execute("INSERT INTO server_runtime (server_id, state, updated_at) VALUES (1, 'stopped', '2026-11-29T10:00:00')")
        conn.commit()
    assert database.migrate(db)[0] == "0007"
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        server = dict(conn.execute("SELECT * FROM server_instances").fetchone())
        run = dict(conn.execute("SELECT * FROM server_runtime").fetchone())
        conn.execute("INSERT INTO server_instances (name, driver_name, install_path) VALUES ('N', 'enshrouded', 'C:/n')")
        new = dict(conn.execute("SELECT * FROM server_instances WHERE name = 'N'").fetchone())
    assert server["name"] == "E" and server["auto_update_game"] == 1 and new["auto_update_game"] == 1
    assert server["game_build_latest"] is None and server["game_checked_at"] is None and server["game_check_error"] is None
    assert run["state"] == "stopped"
    assert (tmp_path / "hub.db.0006.bak").exists()


def test_the_game_update_settings_can_be_stored(db):
    sid = database.create_instance_sync("E", "enshrouded", "C:/e")
    assert database.get_instance_sync(sid)["auto_update_game"] == 1
    database.update_instance_settings_sync(sid, auto_update_game=0, game_build_latest=26430253,
                                           game_checked_at="2026-11-30T05:00:00+01:00", game_check_error=None)
    inst = database.get_instance_sync(sid)
    assert inst["auto_update_game"] == 0 and inst["game_build_latest"] == 26430253


# --- 0008: the environment a game was started with (change bellwright-driver D2) ----------------

def test_0008_adds_the_run_environment_and_keeps_the_states(tmp_path):
    scripts = tmp_path / "migrations-0007"
    shutil.copytree(REPO_MIGRATIONS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    for later in (scripts / "versions").glob("*.py"):
        if later.name[:4] > "0007":
            later.unlink()
    db = tmp_path / "hub.db"
    database.migrate(db, script_location=scripts)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO server_instances (id, name, driver_name, install_path) VALUES (1, 'B', 'bellwright', 'C:/b')")
        conn.execute("INSERT INTO server_runtime (server_id, state, pid, updated_at) VALUES (1, 'running', 4242, '2026-12-18T10:00:00')")
        conn.commit()
    assert database.migrate(db) == ["0008"]
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        run = dict(conn.execute("SELECT * FROM server_runtime").fetchone())
        server = dict(conn.execute("SELECT * FROM server_instances").fetchone())
    assert run["state"] == "running" and run["pid"] == 4242 and run["run_env"] is None
    assert server["name"] == "B"
    assert (tmp_path / "hub.db.0007.bak").exists()
