"""The panel's database: SQLite through SQLAlchemy Core, schema versioned with Alembic (design D1).

Every public coroutine (``get_instance``, ``create_backup_record``...) has a synchronous twin with
the ``_sync`` suffix for job threads and the CLI; the coroutine runs it in a worker thread. Results
are plain dicts with the same keys and values as before SQLAlchemy.
"""

from __future__ import annotations

import asyncio
import functools
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Optional

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, delete, event, insert, inspect, select, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

from core.db_schema import backups, server_instances, users

__all__ = ["DatabaseError", "DatabaseUpgradeError", "DatabaseVersionError", "IntegrityError",
           "SCHEMA_HEAD", "init_db", "migrate", "get_engine"]

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
SCHEMA_HEAD = "0007"          # newest revision in migrations/versions (checked by a test)
PRE_VERSIONING_REVISION = "0001"

_db_path: str = ""
_engines: dict[str, Engine] = {}


class DatabaseError(Exception):
    """The database cannot be used; the message says why and what to do."""


class DatabaseVersionError(DatabaseError):
    """The database was upgraded by a newer panel version than this one."""


class DatabaseUpgradeError(DatabaseError):
    """An upgrade step failed; the database was left at its previous revision."""


# --- Engine -----------------------------------------------------------------------------------

def _make_engine(path: Path) -> Engine:
    # autocommit=False (Python 3.12+): the sqlite3 driver keeps a transaction open, so DDL and DML
    # are both transactional and a failed migration rolls back (SQLAlchemy SQLite dialect docs).
    # NullPool: one connection per operation, nothing left open that would lock the file.
    engine = create_engine(URL.create("sqlite", database=str(path)), poolclass=NullPool,
                           connect_args={"autocommit": False, "timeout": 5})

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        # PRAGMA foreign_keys is ignored inside a transaction: switch autocommit on to set it.
        previous = dbapi_connection.autocommit
        dbapi_connection.autocommit = True
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
        dbapi_connection.autocommit = previous

    return engine


def get_engine() -> Engine:
    """Engine for the database selected by ``init_db``."""
    if not _db_path:
        raise DatabaseError("The database has not been opened yet (init_db was not called).")
    engine = _engines.get(_db_path)
    if engine is None:
        engine = _engines[_db_path] = _make_engine(Path(_db_path))
    return engine


def current_revision() -> str | None:
    """The schema revision of the open database (change update-safety D1)."""
    with get_engine().connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


# --- Migrations -------------------------------------------------------------------------------

def _alembic_config(script_location: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location))
    return cfg


def _backup_copy(path: Path, revision: str) -> Path:
    target = path.with_name(f"{path.name}.{revision}.bak")
    with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(target)) as dest:
        source.backup(dest)
    return target


def _enable_wal(path: Path) -> None:
    # journal_mode cannot change inside a transaction, so use a plain driver connection.
    with closing(sqlite3.connect(path, autocommit=True)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")


def migrate(path: str | Path, script_location: str | Path | None = None) -> list[str]:
    """Bring the database at ``path`` to the newest revision; returns the revisions applied.

    A database without revision information but with the original tables is stamped as the
    pre-versioning revision first. Before changing an existing file a ``<name>.<revision>.bak``
    copy is made next to it.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists() and path.stat().st_size > 0
    scripts = ScriptDirectory.from_config(_alembic_config(Path(script_location or MIGRATIONS_DIR)))
    head = scripts.get_current_head()
    engine = _make_engine(path)
    try:
        with engine.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
            tables = set(inspect(conn).get_table_names())
        if current is None and "users" in tables:
            current_for_plan = PRE_VERSIONING_REVISION
        else:
            current_for_plan = current
        if current_for_plan is not None:
            try:
                known = scripts.get_revision(current_for_plan)
            except Exception:  # Alembic raises a resolution error for an unknown revision id
                known = None
            if known is None:
                raise DatabaseVersionError(
                    f"The database {path} is from a newer version of the panel (schema revision "
                    f"{current_for_plan}; this version knows up to {head}). Update the panel, or "
                    f"restore the copy made before that upgrade ({path.name}.<revision>.bak).")
        pending = [rev.revision for rev in scripts.iterate_revisions(head, current_for_plan or "base")]
        pending.reverse()
        if not pending:
            return []
        if existed:
            _backup_copy(path, current_for_plan or "0000")
        cfg = _alembic_config(Path(script_location or MIGRATIONS_DIR))
        try:
            with engine.connect() as conn:
                cfg.attributes["connection"] = conn
                if current is None and current_for_plan == PRE_VERSIONING_REVISION:
                    command.stamp(cfg, PRE_VERSIONING_REVISION)
                    conn.commit()
                command.upgrade(cfg, head)
                conn.commit()
        except Exception as exc:
            with engine.connect() as conn:
                left_at = MigrationContext.configure(conn).get_current_revision()
            raise DatabaseUpgradeError(
                f"The database {path} could not be upgraded to schema revision {head} ({exc}). It was "
                f"left unchanged at revision {left_at}; the previous panel version still works with it."
            ) from exc
        _enable_wal(path)
        return pending
    finally:
        engine.dispose()


async def init_db(path: str):
    """Migrate the database at ``path`` and use it for every following call."""
    global _db_path
    await asyncio.to_thread(migrate, path)
    _db_path = path


# --- Helpers ----------------------------------------------------------------------------------

def _one(stmt) -> Optional[dict]:
    with get_engine().connect() as conn:
        row = conn.execute(stmt).mappings().first()
        return dict(row) if row else None


def _all(stmt) -> list[dict]:
    with get_engine().connect() as conn:
        return [dict(row) for row in conn.execute(stmt).mappings()]


def _write(stmt) -> Any:
    with get_engine().begin() as conn:
        result = conn.execute(stmt)
        return result.inserted_primary_key[0] if result.is_insert else None


def _coroutine(fn: Callable) -> Callable:
    """The async face of a ``*_sync`` function: same arguments, runs in a worker thread."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)
    wrapper.__name__ = wrapper.__qualname__ = fn.__name__.removesuffix("_sync")
    return wrapper


# --- Users ------------------------------------------------------------------------------------

def get_user_by_username_sync(username: str) -> Optional[dict]:
    return _one(select(users).where(users.c.username == username))


def get_user_by_id_sync(user_id: int) -> Optional[dict]:
    return _one(select(users).where(users.c.id == user_id))


def create_user_sync(username: str, hashed_password: str) -> int:
    return _write(insert(users).values(username=username, hashed_password=hashed_password))


def update_user_password_sync(user_id: int, hashed_password: str) -> None:
    _write(update(users).where(users.c.id == user_id).values(hashed_password=hashed_password))


def change_user_password_sync(user_id: int, hashed_password: str) -> int:
    """Set a new password: clears the mandatory-change flag and returns the new session version,
    which ends every session issued before (design D10, D11)."""
    with get_engine().begin() as conn:
        conn.execute(update(users).where(users.c.id == user_id).values(
            hashed_password=hashed_password, must_change_password=0,
            session_version=users.c.session_version + 1))
        return conn.execute(select(users.c.session_version).where(users.c.id == user_id)).scalar_one()


def set_user_language_sync(user_id: int, language: str | None) -> None:
    _write(update(users).where(users.c.id == user_id).values(language=language))


def set_must_change_password_sync(user_id: int, required: bool) -> None:
    _write(update(users).where(users.c.id == user_id).values(must_change_password=1 if required else 0))


# --- Server instances -------------------------------------------------------------------------

def list_instances_sync() -> list[dict]:
    return _all(select(server_instances).order_by(server_instances.c.name))


def get_instance_sync(instance_id: int) -> Optional[dict]:
    return _one(select(server_instances).where(server_instances.c.id == instance_id))


def create_instance_sync(name: str, driver_name: str, install_path: str, config_json: str = "{}") -> int:
    # Automatic restart is on for every new server (change unattended-servers; see migration 0006).
    return _write(insert(server_instances).values(name=name, driver_name=driver_name,
                                                  install_path=install_path, config_json=config_json,
                                                  auto_restart=1))


# Per-server settings the operator changes on the server page (change unattended-servers D7).
INSTANCE_SETTINGS = frozenset({"auto_restart", "maintenance_enabled", "maintenance_time", "keep_auto_backups",
                               "last_maintenance_at", "last_maintenance_result",
                               "auto_update_game", "game_build_latest", "game_checked_at", "game_check_error"})


def update_instance_settings_sync(instance_id: int, **values: Any) -> None:
    unknown = set(values) - INSTANCE_SETTINGS
    if unknown:
        raise TypeError(f"unknown server settings: {sorted(unknown)}")
    _write(update(server_instances).where(server_instances.c.id == instance_id).values(**values))


def confirm_ports_sync(instance_id: int) -> None:
    """The operator confirmed the server's ports are forwarded (step guide)."""
    from datetime import datetime

    _write(update(server_instances).where(server_instances.c.id == instance_id)
           .values(ports_confirmed_at=datetime.now().astimezone().isoformat(timespec="seconds")))


def update_instance_config_sync(instance_id: int, config_json: str) -> None:
    _write(update(server_instances).where(server_instances.c.id == instance_id).values(config_json=config_json))


def delete_instance_sync(instance_id: int) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(backups).where(backups.c.server_id == instance_id))
        conn.execute(delete(server_instances).where(server_instances.c.id == instance_id))


# --- Backups ----------------------------------------------------------------------------------

def list_backups_sync(server_id: Optional[int] = None) -> list[dict]:
    stmt = select(backups).order_by(backups.c.created_at.desc())
    if server_id is not None:
        stmt = stmt.where(backups.c.server_id == server_id)
    return _all(stmt)


def create_backup_record_sync(server_id: int, filename: str, path: str, size_bytes: int,
                              is_auto: bool = False) -> int:
    return _write(insert(backups).values(server_id=server_id, filename=filename, path=path,
                                         size_bytes=size_bytes, is_auto=1 if is_auto else 0))


def get_backup_sync(backup_id: int) -> Optional[dict]:
    return _one(select(backups).where(backups.c.id == backup_id))


def delete_backup_record_sync(backup_id: int) -> None:
    _write(delete(backups).where(backups.c.id == backup_id))


def sync_backups_sync(server_id: int, backup_dir: str) -> list[dict]:
    """Reconcile the backups table with what is on disk.

    Removes records whose file no longer exists and registers ZIPs in ``backup_dir`` that belong
    to this server but are not recorded. Returns the up-to-date list.
    """
    existing = list_backups_sync(server_id)
    for record in existing:
        if not Path(record["path"]).exists():
            delete_backup_record_sync(record["id"])

    inst = get_instance_sync(server_id)
    backup_path = Path(backup_dir)
    if not inst or not backup_path.exists():
        return list_backups_sync(server_id)

    from core.backup_manager import safe_name

    known_paths = {record["path"] for record in existing}
    # Names produced by backup_manager / routers.backups:
    #   <safe>_<YYYYmmdd_HHMMSS>.zip, <safe>_upload_*.zip, <safe>_import_*.zip
    # Anchoring on those suffixes stops server "Ensh" claiming "Ensh_2_*" ZIPs.
    own = re.compile(rf"^{re.escape(safe_name(inst['name']))}_(\d{{8}}_\d{{6}}|upload_|import_)")
    for zip_file in sorted(backup_path.glob("*.zip")):
        if str(zip_file) in known_paths or not own.match(zip_file.name):
            continue
        create_backup_record_sync(server_id, zip_file.name, str(zip_file), zip_file.stat().st_size)
    return list_backups_sync(server_id)


get_user_by_username = _coroutine(get_user_by_username_sync)
get_user_by_id = _coroutine(get_user_by_id_sync)
create_user = _coroutine(create_user_sync)
update_user_password = _coroutine(update_user_password_sync)
change_user_password = _coroutine(change_user_password_sync)
set_user_language = _coroutine(set_user_language_sync)
set_must_change_password = _coroutine(set_must_change_password_sync)
list_instances = _coroutine(list_instances_sync)
get_instance = _coroutine(get_instance_sync)
create_instance = _coroutine(create_instance_sync)
update_instance_config = _coroutine(update_instance_config_sync)
confirm_ports = _coroutine(confirm_ports_sync)
delete_instance = _coroutine(delete_instance_sync)
list_backups = _coroutine(list_backups_sync)
create_backup_record = _coroutine(create_backup_record_sync)
get_backup = _coroutine(get_backup_sync)
delete_backup_record = _coroutine(delete_backup_record_sync)
sync_backups = _coroutine(sync_backups_sync)
