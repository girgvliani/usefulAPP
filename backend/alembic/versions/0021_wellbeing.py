"""wellbeing checks (WHO-5)

Revision ID: 0021
Revises: 0020
Create Date: 2026-10-14

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: Union[str, None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "wellbeing_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.UniqueConstraint("user_id", "day", name="uq_wellbeing_user_day"),
    )
    op.create_index("ix_wellbeing_checks_user_id", "wellbeing_checks", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_wellbeing_checks_user_id", table_name="wellbeing_checks")
    op.drop_table("wellbeing_checks")
