"""Database schema as SQLAlchemy Core tables (design D1, D2).

This is the schema the code queries. Migrations in ``migrations/versions`` are frozen copies of each
step and never import this module's tables, so changing a table here always needs a new revision.
Text timestamps stay ``Text`` so query results keep the strings SQLite stores.
"""

from __future__ import annotations

from sqlalchemy import Column, Float, ForeignKey, Index, Integer, MetaData, Table, Text, text

metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", Text, unique=True, nullable=False),
    Column("hashed_password", Text, nullable=False),
    Column("created_at", Text, server_default=text("CURRENT_TIMESTAMP")),
    Column("language", Text),                                   # chosen UI language, or None
    Column("must_change_password", Integer, nullable=False, server_default=text("0")),
    Column("session_version", Integer, nullable=False, server_default=text("0")),  # bumped on password change
)

server_instances = Table(
    "server_instances", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False),
    Column("driver_name", Text, nullable=False),
    Column("install_path", Text, nullable=False),
    Column("config_json", Text, server_default=text("'{}'")),
    Column("auto_restart", Integer, server_default=text("0")),   # 1 from create_instance (0006)
    Column("created_at", Text, server_default=text("CURRENT_TIMESTAMP")),
    Column("ports_confirmed_at", Text),                         # the operator opened the ports (guide)
    # Nightly maintenance (spec server-maintenance): stop, back up, start at maintenance_time.
    Column("maintenance_enabled", Integer, nullable=False, server_default=text("1")),
    Column("maintenance_time", Text, nullable=False, server_default=text("'05:00'")),   # HH:MM local
    Column("keep_auto_backups", Integer, nullable=False, server_default=text("7")),
    Column("last_maintenance_at", Text),                        # the slot of the last run (ISO)
    Column("last_maintenance_result", Text),                    # stored message
    # Game updates (spec game-updates): the maintenance installs them; the last check's result.
    Column("auto_update_game", Integer, nullable=False, server_default=text("1")),
    Column("game_build_latest", Integer),                       # public build on Steam
    Column("game_checked_at", Text),
    Column("game_check_error", Text),                           # stored message
)

backups = Table(
    "backups", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("server_id", Integer, ForeignKey("server_instances.id"), nullable=False),
    Column("filename", Text, nullable=False),
    Column("path", Text, nullable=False),
    Column("size_bytes", Integer, server_default=text("0")),
    Column("is_auto", Integer, server_default=text("0")),
    Column("created_at", Text, server_default=text("CURRENT_TIMESTAMP")),
)

server_runtime = Table(
    "server_runtime", metadata,
    Column("server_id", Integer, ForeignKey("server_instances.id", ondelete="CASCADE"), primary_key=True),
    Column("state", Text, nullable=False),
    Column("pid", Integer),
    Column("pid_create_time", Float),
    Column("exe", Text),
    Column("console_log", Text),
    Column("run_log", Text),
    Column("started_at", Text),
    Column("stop_requested", Integer, nullable=False, server_default=text("0")),
    Column("last_exit_code", Integer),
    Column("last_exit_at", Text),
    Column("last_reason", Text),
    Column("last_lines", Text),
    Column("notice", Text),                                     # last start notice (stored message), e.g. firewall
    Column("restart_note", Text),                               # last automatic restart (stored message)
    Column("run_env", Text),                                    # JSON: the driver environment of the run (0008)
    Column("updated_at", Text, nullable=False),
)

JOB_KINDS = ("install", "update", "repair")
JOB_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled", "interrupted")
ACTIVE_JOB_STATUSES = ("queued", "running")

jobs = Table(
    "jobs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("server_id", Integer, ForeignKey("server_instances.id", ondelete="CASCADE"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("started_at", Text),
    Column("ended_at", Text),
    Column("progress", Float),
    Column("phase", Text),
    Column("result", Text),
    Column("log_path", Text),
    Column("attempt", Integer, nullable=False, server_default=text("0")),
    Column("owner_pid", Integer),
    Column("owner_create_time", Float),
    Column("owner_kind", Text),
)
Index("jobs_one_active", jobs.c.server_id, unique=True,
      sqlite_where=jobs.c.status.in_(ACTIVE_JOB_STATUSES))
Index("jobs_by_server", jobs.c.server_id, jobs.c.id)
