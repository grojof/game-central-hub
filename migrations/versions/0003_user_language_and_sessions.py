"""User language, mandatory password change and session version (change panel-foundation, D13).

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("language", sa.Text))
        batch.add_column(sa.Column("must_change_password", sa.Integer, nullable=False, server_default=sa.text("0")))
        batch.add_column(sa.Column("session_version", sa.Integer, nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("session_version")
        batch.drop_column("must_change_password")
        batch.drop_column("language")
