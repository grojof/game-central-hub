"""Server runtime state and jobs (change server-runtime-and-jobs, design D2).

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "server_runtime",
        sa.Column("server_id", sa.Integer, sa.ForeignKey("server_instances.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("pid", sa.Integer),
        sa.Column("pid_create_time", sa.Float),
        sa.Column("exe", sa.Text),
        sa.Column("console_log", sa.Text),
        sa.Column("run_log", sa.Text),
        sa.Column("started_at", sa.Text),
        sa.Column("stop_requested", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("last_exit_code", sa.Integer),
        sa.Column("last_exit_at", sa.Text),
        sa.Column("last_reason", sa.Text),
        sa.Column("last_lines", sa.Text),
        sa.Column("updated_at", sa.Text, nullable=False),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("server_id", sa.Integer, sa.ForeignKey("server_instances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("started_at", sa.Text),
        sa.Column("ended_at", sa.Text),
        sa.Column("progress", sa.Float),
        sa.Column("phase", sa.Text),
        sa.Column("result", sa.Text),
        sa.Column("log_path", sa.Text),
        sa.Column("attempt", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("owner_pid", sa.Integer),
        sa.Column("owner_create_time", sa.Float),
        sa.Column("owner_kind", sa.Text),
        sa.CheckConstraint("kind IN ('install', 'update', 'repair')", name="jobs_kind"),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'interrupted')",
                           name="jobs_status"),
    )
    # One active job per server, for the panel and manage.py together (design D3).
    op.create_index("jobs_one_active", "jobs", ["server_id"], unique=True,
                    sqlite_where=sa.text("status IN ('queued', 'running')"))
    op.create_index("jobs_by_server", "jobs", ["server_id", "id"])


def downgrade() -> None:
    op.drop_index("jobs_by_server", table_name="jobs")
    op.drop_index("jobs_one_active", table_name="jobs")
    op.drop_table("jobs")
    op.drop_table("server_runtime")
