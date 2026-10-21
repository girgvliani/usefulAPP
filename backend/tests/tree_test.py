"""The skill tree's numbers: trunk rings from great Discipline weeks, a branch per found skill that thickens
with strong weeks, leaves from learning (and autumn when nothing was learned for a week)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "tree-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    c.patch("/profile", json={"timezone": "UTC"})
    return c


today = datetime.now(timezone.utc).date()
day = lambda back: (today - timedelta(days=back)).isoformat()
c = client("tree@example.com")

# A seed: nothing yet
t = c.get("/skills/tree").json()
assert t["areas"] == [] and t["trunk"]["rings"] == 0 and t["leaves"]["count"] == 0 and not t["leaves"]["fresh"], t

# Three weeks of keeping your word: in bed 7-9h, push-ups, showers, every day
c.post("/daily-logs/batch", json={"days": [{"date": day(b), "sleep": {"hours": 8}, "body": {"pushups": 100, "shower": True}} for b in range(0, 21)]})
# Coding ten days in a row (an hour each), Spanish once, 40 minutes of learning today
for b in range(10):
    assert c.post("/journal", json={"text": "coded", "day": day(b), "items": [{"type": "skill", "target": "coding", "value": 60}]}).status_code == 201
c.post("/journal", json={"text": "spanish", "day": day(2), "items": [{"type": "skill", "target": "spanish", "value": 20}]})
c.put(f"/daily-logs/{day(0)}", json={"mind": {"learning_min": 40}})

t = c.get("/skills/tree").json()
assert t["trunk"]["rings"] >= 2 and t["trunk"]["discipline"] >= 70, t["trunk"]
assert [a["key"] for a in t["areas"]] == ["tech", "words"], [a["key"] for a in t["areas"]]
coding = t["areas"][0]["skills"][0]
# This week: 7 days (strong); the week before: 3 (not)
assert coding["key"] == "coding" and coding["strong_weeks"] == 1 and coding["days_this_week"] == 7 and coding["today"], coding
assert coding["level"] == 4, coding  # 25 + 10 days × 30 XP = 325 XP
assert coding["idle_days"] == 0 and 0 <= coding["progress"] < 1 and coding["days"] == 10 and coding["minutes"] == 600, coding
spanish = t["areas"][1]["skills"][0]
assert spanish["idle_days"] == 2 and t["rules"]["dry_days"] == 14, spanish  # last practised two days ago
assert t["leaves"] == {"count": 15, "minutes": 60, "chapters": 0, "fresh": True}, t["leaves"]  # (40 + 20 Spanish) / 4

# A week without learning: the leaves stay, but turn
old = client("old-tree@example.com")
old.put(f"/daily-logs/{day(9)}", json={"mind": {"learning_min": 80}})
t = old.get("/skills/tree").json()
assert t["leaves"]["count"] == 20 and not t["leaves"]["fresh"], t["leaves"]
print("tree ok:", c.get("/skills/tree").json()["trunk"])
