"""Servers that run unattended (change unattended-servers, D2 and D7).

- Automatic restart after a crash is on for every server, existing and new. The column's own
  default stays 0: changing it would make SQLite rebuild server_instances, and dropping the old
  table with foreign keys on would delete the runtime rows and jobs that reference it. New
  servers get 1 from database.create_instance.
- The nightly maintenance settings (on at 05:00, keeping 7 automatic backups) and the time and
  result (a stored catalog message) of the last one.
- A note about the last automatic restart, a stored catalog message like last_reason.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain ADD COLUMN (no batch): a batch would rebuild server_instances, see above.
    op.add_column("server_instances", sa.Column("maintenance_enabled", sa.Integer, nullable=False,
                                                server_default=sa.text("1")))
    op.add_column("server_instances", sa.Column("maintenance_time", sa.Text, nullable=False,
                                                server_default=sa.text("'05:00'")))
    op.add_column("server_instances", sa.Column("keep_auto_backups", sa.Integer, nullable=False,
                                                server_default=sa.text("7")))
    op.add_column("server_instances", sa.Column("last_maintenance_at", sa.Text))
    op.add_column("server_instances", sa.Column("last_maintenance_result", sa.Text))
    op.execute("UPDATE server_instances SET auto_restart = 1")
    op.add_column("server_runtime", sa.Column("restart_note", sa.Text))


def downgrade() -> None:
    with op.batch_alter_table("server_runtime") as batch:
        batch.drop_column("restart_note")
    with op.batch_alter_table("server_instances") as batch:
        for column in ("last_maintenance_result", "last_maintenance_at", "keep_auto_backups",
                       "maintenance_time", "maintenance_enabled"):
            batch.drop_column(column)
