"""Migration 0019: push-up history moves into the day logs (highest of the day wins, check-in values
kept on top), then the first version's tables go."""
import os
from datetime import date

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

url = os.environ["DATABASE_URL"]
cfg = Config("alembic.ini")
command.upgrade(cfg, "0018")
engine = sa.create_engine(url)
with engine.begin() as db:
    db.execute(sa.text("INSERT INTO users (id, email, hashed_password, last_login) VALUES (1, 'old@example.com', 'x', :d)"), {"d": date(2026, 1, 1)})
    rows = [("2026-01-01", 30), ("2026-01-01", 45), ("2026-01-02", 20), ("2026-01-03", 60), ("2026-01-04", 10)]
    for day, count in rows:
        db.execute(sa.text("INSERT INTO pushup_logs (user_id, date, count) VALUES (1, :d, :c)"), {"d": day, "c": count})
    logs = sa.table("daily_logs", sa.column("user_id"), sa.column("date"), sa.column("auto", sa.JSON), sa.column("manual", sa.JSON))
    # 01-02: the phone said 25 (more than the log); 01-03: a check-in said 50 (less); 01-04: a check-in said 70 (more)
    db.execute(logs.insert(), [
        {"user_id": 1, "date": date(2026, 1, 2), "auto": {"body": {"pushups": 25, "steps": 9000}}, "manual": {}},
        {"user_id": 1, "date": date(2026, 1, 3), "auto": {}, "manual": {"body": {"pushups": 50}, "sleep": {"hours": 8}}},
        {"user_id": 1, "date": date(2026, 1, 4), "auto": {}, "manual": {"body": {"pushups": 70}}},
    ])
    db.execute(sa.text("INSERT INTO habits (user_id, type, streak) VALUES (1, 'shower', 3)"))

command.upgrade(cfg, "head")
with engine.connect() as db:
    logs = sa.table("daily_logs", sa.column("user_id"), sa.column("date"), sa.column("auto", sa.JSON), sa.column("manual", sa.JSON))
    got = {str(r.date): (r.auto, r.manual) for r in db.execute(sa.select(logs.c.date, logs.c.auto, logs.c.manual))}
    names = set(sa.inspect(db).get_table_names())
merged = lambda d: {**got[d][0].get("body", {}), **got[d][1].get("body", {})}["pushups"]
assert merged("2026-01-01") == 45 and got["2026-01-01"][1] == {}, got["2026-01-01"]  # new row, phone side, the day's best
assert merged("2026-01-02") == 25 and got["2026-01-02"][0]["body"]["steps"] == 9000  # the phone's higher value stays
assert merged("2026-01-03") == 60 and got["2026-01-03"][1]["sleep"] == {"hours": 8}  # the check-in is raised to the log's best
assert merged("2026-01-04") == 70  # a higher check-in stays
assert not names & {"habits", "pushup_logs", "screen_time_logs", "social_interactions", "daily_scores", "achievements"}, names
indexes = {i["name"] for t in ("book_entries", "meals") for i in sa.inspect(engine).get_indexes(t)}
assert {"ix_book_entries_user_book_day", "ix_meals_user_date"} <= indexes, indexes
command.downgrade(cfg, "0018")  # and back, cleanly
command.upgrade(cfg, "head")
print("legacy migration ok")
