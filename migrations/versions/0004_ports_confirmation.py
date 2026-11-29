"""The operator confirmed a server's ports on the router (change panel-design-system, D6).

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("server_instances") as batch:
        batch.add_column(sa.Column("ports_confirmed_at", sa.Text))


def downgrade() -> None:
    with op.batch_alter_table("server_instances") as batch:
        batch.drop_column("ports_confirmed_at")
