"""study books: lessons finished, cards scheduled like Anki, a day's listening, reading and reviews

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-06

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: Union[str, None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _user() -> sa.Column:
    return sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    with op.batch_alter_table("user_books") as batch:
        batch.add_column(sa.Column("study", sa.JSON(), nullable=False, server_default="{}"))
    op.create_table(
        "study_lessons",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user(),
        sa.Column("book_key", sa.String(30), nullable=False),
        sa.Column("lesson_id", sa.String(20), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.UniqueConstraint("user_id", "book_key", "lesson_id", name="uq_study_lesson"),
    )
    op.create_index("ix_study_lessons_user_id", "study_lessons", ["user_id"])
    op.create_table(
        "study_cards",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user(),
        sa.Column("book_key", sa.String(30), nullable=False),
        sa.Column("card_id", sa.String(30), nullable=False),
        sa.Column("interval", sa.Integer(), nullable=False),
        sa.Column("ease", sa.Float(), nullable=False),
        sa.Column("reps", sa.Integer(), nullable=False),
        sa.Column("lapses", sa.Integer(), nullable=False),
        sa.Column("due", sa.Date(), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.UniqueConstraint("user_id", "book_key", "card_id", name="uq_study_card"),
    )
    op.create_index("ix_study_cards_user_id", "study_cards", ["user_id"])
    op.create_table(
        "study_days",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user(),
        sa.Column("book_key", sa.String(30), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("listen_s", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("read_s", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_s", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reviews", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("new_cards", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("user_id", "book_key", "day", name="uq_study_day"),
    )
    op.create_index("ix_study_days_user_id", "study_days", ["user_id"])


def downgrade() -> None:
    for table in ("study_days", "study_cards", "study_lessons"):
        op.drop_index(f"ix_{table}_user_id", table)
        op.drop_table(table)
    with op.batch_alter_table("user_books") as batch:
        batch.drop_column("study")
