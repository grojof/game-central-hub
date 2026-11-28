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

revision = "0003"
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


def _rows(path: Path) -> dict[str, list[tuple]]:
    with closing(sqlite3.connect(path)) as conn:
        return {t: conn.execute(f"SELECT * FROM {t} ORDER BY id").fetchall()
                for t in ("users", "server_instances", "backups")}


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
    (scripts / "versions" / "0003_broken.py").write_text(BROKEN_REVISION.format(head=database.SCHEMA_HEAD), encoding="utf-8")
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
    assert _rows(db) == before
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
    assert inst["name"] == "Ensh" and inst["config_json"] == '{"a": 2}' and inst["auto_restart"] == 0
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
