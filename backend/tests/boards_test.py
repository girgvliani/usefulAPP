"""Leaderboards by improvement (Phase 11.6): XP gained this week / month, pace against your own usual,
badges earned lately (only when achievements are shared), and the global board by period."""
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import EarnedAchievement, User

today = date.today()
day = lambda back: (today - timedelta(days=back)).isoformat()


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "board-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


vet, new = client("veteran@example.com"), client("newcomer@example.com")
# The veteran logged a lot a month ago and little this week; the newcomer only this week
vet.post("/daily-logs/batch", json={"days": [{"date": day(b), "sleep": {"hours": 8}, "body": {"steps": 12000, "pushups": 100}} for b in range(8, 36)]})
vet.post("/daily-logs/batch", json={"days": [{"date": day(0), "sleep": {"hours": 8}}]})
new.post("/daily-logs/batch", json={"days": [{"date": day(b), "sleep": {"hours": 8}, "body": {"steps": 12000, "pushups": 100}} for b in range(0, 7)]})
for c in (vet, new):
    c.get("/stats/level")  # earns the achievements
    c.patch("/friends/sharing", json={"level": True, "leaderboard": True})

# The veteran earned their achievements back then, when they did the work
with SessionLocal() as db:
    vet_id = db.scalar(select(User.id).where(User.email == "veteran@example.com"))
    for row in db.scalars(select(EarnedAchievement).where(EarnedAchievement.user_id == vet_id)):
        row.earned_at = datetime.now(timezone.utc) - timedelta(days=20)
    db.commit()

# Friends: the veteran sees the newcomer's week, month and pace
vet.post("/friends/requests", json={"code": new.get("/friends").json()["code"]})
new.post(f"/friends/requests/{new.get('/friends').json()['incoming'][0]['request_id']}/accept")
rows = {r["me"]: r for r in vet.get("/friends/leaderboard").json()}
mine, theirs = rows[True]["level"], rows[False]["level"]
assert {"week_xp", "month_xp", "pace"} <= set(theirs), theirs
assert theirs["week_xp"] > mine["week_xp"], (theirs["week_xp"], mine["week_xp"])  # the newcomer wins the week
assert mine["xp"] > 0 and mine["pace"] is not None and mine["pace"] < 0, mine  # the veteran slowed down
assert theirs["pace"] is None  # no usual yet to compare with
assert "badges_week" not in theirs  # achievements aren't shared
new.patch("/friends/sharing", json={"achievements": True})
theirs = next(r for r in vet.get("/friends/leaderboard").json() if not r["me"])["level"]
assert theirs["badges_week"] >= 1 and theirs["badges_month"] >= theirs["badges_week"], theirs

# Achievements earned a while ago count in the month, not the week
mine = next(r for r in vet.get("/friends/leaderboard").json() if r["me"])["level"]
assert mine["badges_week"] == 0 and mine["badges_month"] >= 1, mine

# Global: all time puts the veteran first, this week the newcomer
order = lambda by: [r["name"] for r in vet.get(f"/friends/global?by={by}").json()["top"]]
names = {r["me"]: r["name"] for r in vet.get("/friends/global").json()["top"]}
board = vet.get("/friends/global?by=week").json()
assert board["by"] == "week" and {"week_xp", "month_xp"} <= set(board["top"][0])
assert order("all")[0] == names[True] and order("week")[0] == names[False], (order("all"), order("week"))
assert vet.get("/friends/global?by=year").status_code == 422
print("boards ok", order("all"), order("week"))
