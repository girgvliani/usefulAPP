"""drop the first version's tables; push-up history moves into the day logs; indexes

Revision ID: 0019
Revises: 0018
Create Date: 2026-10-13

Push-up logs are copied into each day's log first ("highest count of the day wins", as the stats
always read them): into the check-in value if that day has one, otherwise into the phone side.
Habits, screen-time logs, social interactions, daily scores and the old per-skill achievements were
only used by endpoints the apps no longer call; their rows go.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: Union[str, None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY = ("habits", "pushup_logs", "screen_time_logs", "social_interactions", "daily_scores", "achievements")


# Typed views of the tables the copy touches, so JSON is written right on Postgres and SQLite alike
daily_logs = sa.table("daily_logs", sa.column("id", sa.Integer), sa.column("user_id", sa.Integer), sa.column("date", sa.Date),
                      sa.column("auto", sa.JSON), sa.column("manual", sa.JSON))
pushup_logs = sa.table("pushup_logs", sa.column("user_id", sa.Integer), sa.column("date", sa.Date), sa.column("count", sa.Integer))


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "pushup_logs" in tables:
        best = bind.execute(sa.select(pushup_logs.c.user_id, pushup_logs.c.date, sa.func.max(pushup_logs.c.count))
                            .group_by(pushup_logs.c.user_id, pushup_logs.c.date)).fetchall()
        for user_id, day, count in best:
            row = bind.execute(sa.select(daily_logs.c.id, daily_logs.c.auto, daily_logs.c.manual)
                               .where(daily_logs.c.user_id == user_id, daily_logs.c.date == day)).fetchone()
            if row is None:
                bind.execute(daily_logs.insert().values(user_id=user_id, date=day, auto={"body": {"pushups": count}}, manual={}))
                continue
            auto, manual = dict(row.auto or {}), dict(row.manual or {})
            source = manual if "pushups" in (manual.get("body") or {}) else auto
            body = dict(source.get("body") or {})
            body["pushups"] = max(int(body.get("pushups") or 0), int(count))
            source["body"] = body
            bind.execute(daily_logs.update().where(daily_logs.c.id == row.id).values(auto=auto, manual=manual))
    for table in LEGACY:
        if table in tables:
            op.drop_table(table)
    if bind.dialect.name == "postgresql":  # the habit kinds were a Postgres enum type of their own
        op.execute("DROP TYPE IF EXISTS habittype")

    # Lookups by person and book, and by person and day
    op.create_index("ix_book_entries_user_book_day", "book_entries", ["user_id", "book_key", "day"])
    op.create_index("ix_meals_user_date", "meals", ["user_id", "date"])


def downgrade() -> None:
    op.drop_index("ix_meals_user_date", table_name="meals")
    op.drop_index("ix_book_entries_user_book_day", table_name="book_entries")
    # The tables come back empty: their rows are gone (push-ups stay in the day logs)
    user = lambda: sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    op.create_table("habits", sa.Column("id", sa.Integer(), primary_key=True), user(),
                    sa.Column("type", sa.Enum("shower", "workout", name="habittype"), nullable=False),
                    sa.Column("streak", sa.Integer(), nullable=False), sa.Column("last_done", sa.Date(), nullable=True),
                    sa.UniqueConstraint("user_id", "type", name="uq_habit_user_type"))
    op.create_table("pushup_logs", sa.Column("id", sa.Integer(), primary_key=True), user(),
                    sa.Column("date", sa.Date(), nullable=False), sa.Column("count", sa.Integer(), nullable=False))
    op.create_table("screen_time_logs", sa.Column("id", sa.Integer(), primary_key=True), user(),
                    sa.Column("date", sa.Date(), nullable=False), sa.Column("hours", sa.Float(), nullable=False),
                    sa.UniqueConstraint("user_id", "date", name="uq_screen_time_user_date"))
    op.create_table("social_interactions", sa.Column("id", sa.Integer(), primary_key=True), user(),
                    sa.Column("week_start", sa.Date(), nullable=False), sa.Column("weekly_count", sa.Integer(), nullable=False),
                    sa.UniqueConstraint("user_id", name="uq_social_user"))
    op.create_table("daily_scores", sa.Column("id", sa.Integer(), primary_key=True), user(),
                    sa.Column("date", sa.Date(), server_default=sa.func.current_date()),
                    sa.Column("score", sa.Integer(), nullable=False), sa.Column("grade", sa.String(5), nullable=False))
    op.create_table("achievements", sa.Column("id", sa.Integer(), primary_key=True), user(),
                    sa.Column("name", sa.String(255), nullable=False),
                    sa.Column("unlocked_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
