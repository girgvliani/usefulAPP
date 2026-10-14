"""work sessions: where they were started (the timer or the Deep Work book) and their quality

Revision ID: 0022
Revises: 0021
Create Date: 2026-10-14

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: Union[str, None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("work_sessions") as batch:
        batch.add_column(sa.Column("source", sa.String(10), nullable=False, server_default="timer"))
        batch.add_column(sa.Column("quality", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("work_sessions") as batch:
        batch.drop_column("quality")
        batch.drop_column("source")
