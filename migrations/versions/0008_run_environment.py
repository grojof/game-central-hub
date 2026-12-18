"""The environment a game was started with (change bellwright-driver D2).

- server_runtime.run_env: JSON object of the environment variables the driver gave the game at its
  last start (they may be secrets, such as an admin connection's secret). Kept while the run lasts,
  so the panel can ask the game to close in its own way after a panel restart; cleared when the run
  ends.

Plain ADD COLUMN, as in 0006 and 0007.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("server_runtime", sa.Column("run_env", sa.Text))


def downgrade() -> None:
    with op.batch_alter_table("server_runtime") as batch:
        batch.drop_column("run_env")
