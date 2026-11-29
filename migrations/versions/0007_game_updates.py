"""Game update checks and the maintenance's game updates (change game-updates-and-disk, D2).

- auto_update_game: the nightly maintenance installs a pending game update (on for every server).
- game_build_latest, game_checked_at, game_check_error: the last check's public build on Steam,
  its time, and why it failed (a stored catalog message), if it did.

Plain ADD COLUMN, as in 0006: a batch would rebuild server_instances, and with foreign keys on,
dropping the old table deletes the rows that reference it.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("server_instances", sa.Column("auto_update_game", sa.Integer, nullable=False,
                                                server_default=sa.text("1")))
    op.add_column("server_instances", sa.Column("game_build_latest", sa.Integer))
    op.add_column("server_instances", sa.Column("game_checked_at", sa.Text))
    op.add_column("server_instances", sa.Column("game_check_error", sa.Text))


def downgrade() -> None:
    with op.batch_alter_table("server_instances") as batch:
        for column in ("game_check_error", "game_checked_at", "game_build_latest", "auto_update_game"):
            batch.drop_column(column)
