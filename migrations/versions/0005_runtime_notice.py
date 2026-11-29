"""A notice about a server's last start, such as a firewall rule that could not be created
(change game-firewall-and-repair, D4). A stored catalog message, like last_reason.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("server_runtime") as batch:
        batch.add_column(sa.Column("notice", sa.Text))


def downgrade() -> None:
    with op.batch_alter_table("server_runtime") as batch:
        batch.drop_column("notice")
