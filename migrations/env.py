"""Alembic environment for Game Central Hub.

Migrations run only from ``database.migrate()``, which passes an open connection in
``config.attributes["connection"]`` (Alembic cookbook: "Sharing a Connection across one or more
programmatic migration commands"). Each revision runs in its own transaction, so a failing
revision leaves the database at the previous one (design D1).
"""

from alembic import context

from core.db_schema import metadata

config = context.config

if context.is_offline_mode():
    raise RuntimeError("Offline (SQL script) migrations are not supported; use database.migrate().")

connection = config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Migrations run from database.migrate(), which provides the connection.")

context.configure(
    connection=connection,
    target_metadata=metadata,
    transaction_per_migration=True,
    render_as_batch=True,  # SQLite: future ALTERs are generated as batch operations
)
with context.begin_transaction():
    context.run_migrations()
