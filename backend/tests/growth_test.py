"""Growth timeline (Phase 11.5): then against now, and the year in one card."""
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import User

c = TestClient(app)
token = c.post("/auth/register", json={"email": "grow@example.com", "password": "grow-password-1"}).json()["access_token"]
c.headers["Authorization"] = f"Bearer {token}"
today = date.today()
day = lambda back: (today - timedelta(days=back)).isoformat()

# Signed up 120 days ago; logged 3 months ago a little, and well this past week
with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == "grow@example.com"))
    user.created_at = datetime.now(timezone.utc) - timedelta(days=120)
    db.commit()
c.post("/daily-logs/batch", json={"days": [{"date": day(b), "sleep": {"hours": 5}} for b in range(95, 100)]})
c.post("/daily-logs/batch", json={"days": [
    {"date": day(b), "sleep": {"hours": 8}, "body": {"steps": 11000, "pushups": 50}} for b in range(0, 7)]})

level = c.get("/stats/level").json()  # earns any achievements first
g = c.get("/stats/growth").json()
assert g["first_day"] == day(120), g["first_day"]
now, (month, three, year) = g["now"], g["then"]
assert [t["back"] for t in g["then"]] == [30, 90, 365]
assert year["before_start"] and not three["before_start"] and not month["before_start"]
assert len(now["categories"]) == 6 and all({"key", "name", "score"} <= set(cat) for cat in now["categories"])
# XP then never exceeds now, and this week's XP is missing from a month ago
assert year["xp"] <= three["xp"] <= month["xp"] < now["xp"], (year["xp"], three["xp"], month["xp"], now["xp"])
assert now["xp"] == level["xp"] and "per_day" not in level  # the per-day map stays internal
week_xp = sum(h["xp"] for h in level["history"][-7:])
assert now["xp"] - month["xp"] == week_xp + level["sources"]["achievements"], (now["xp"] - month["xp"], week_xp)  # all earned today

y = g["year"]
assert y["since"] == day(120) and not y["whole_year"] and y["days"] == 120, y
assert y["xp"] == now["xp"] and y["levels"] == now["level"], (y, now["xp"])  # nothing before day 120
assert y["checkins"] == 12  # batch uploads default to check-ins (manual)
assert y["best_day"]["xp"] >= max(h["xp"] for h in level["history"]), y["best_day"]
print("growth ok:", {"now": now["level"], "month": month["level"], "year": y})
