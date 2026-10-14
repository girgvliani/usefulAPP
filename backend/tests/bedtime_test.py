"""The bedtime goal: set in the profile, kept by the phone's bed time (30 min grace) or the check-in's
answer, a Bedtime streak and 10 XP a night."""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.services import bedtime

c = TestClient(app)
c.headers["Authorization"] = "Bearer " + c.post("/auth/register", json={"email": "sleepy@example.com", "password": "bed-password-1"}).json()["access_token"]
today = date.today()
day = lambda back: (today - timedelta(days=back)).isoformat()

# The rule itself: across midnight, with grace
assert bedtime.kept({"sleep": {"bed": "23:20"}}, "23:00") is True     # 20 min late: within grace
assert bedtime.kept({"sleep": {"bed": "23:45"}}, "23:00") is False
assert bedtime.kept({"sleep": {"bed": "00:10"}}, "23:45") is True     # just after midnight, still in grace
assert bedtime.kept({"sleep": {"bed": "01:30"}}, "23:45") is False
assert bedtime.kept({"sleep": {"bed": "22:10"}}, "23:00") is True     # early is fine
assert bedtime.kept({"sleep": {"bed": "02:00", "on_time": True}}, "23:00") is True  # the check-in answer wins
assert bedtime.kept({"sleep": {}}, "23:00") is None and bedtime.kept({"sleep": {"bed": "22:00"}}, None) is None

# No goal yet: no Bedtime streak
assert c.get("/profile").json()["bedtime"] is None
assert all(s["key"] != "bedtime" for s in c.get("/stats/streaks").json()["streaks"])
assert c.patch("/profile", json={"bedtime": "25:00"}).status_code == 422
assert c.patch("/profile", json={"bedtime": "23:00"}).json()["bedtime"] == "23:00"

# Three nights kept (phone, phone, check-in), then a streak of 3 and 10 XP for last night
c.post("/daily-logs/batch?source=auto", json={"days": [
    {"date": day(2), "sleep": {"bed": "22:50", "wake": "06:50", "hours": 8}},
    {"date": day(1), "sleep": {"bed": "23:25", "wake": "07:15", "hours": 7.8}},
]})
c.put(f"/daily-logs/{day(0)}", json={"sleep": {"on_time": True}})
streak = next(s for s in c.get("/stats/streaks").json()["streaks"] if s["key"] == "bedtime")
assert streak["current"] == 3 and streak["rule"] == "asleep by 23:00" and streak["done_today"], streak
level = c.get("/stats/level").json()
assert any(t["reason"] == "In bed on time" and t["xp"] == 10 for t in level["today"]), level["today"]

# A late night breaks it; clearing the goal removes the streak; a stats reset keeps the goal
c.put(f"/daily-logs/{day(0)}", json={"sleep": {"on_time": False}})
streak = next(s for s in c.get("/stats/streaks").json()["streaks"] if s["key"] == "bedtime")
assert streak["current"] == 0 or streak["broken_today"], streak
c.delete("/customize")
assert c.get("/profile").json()["bedtime"] == "23:00"
assert c.patch("/profile", json={"bedtime": ""}).json()["bedtime"] is None
assert all(s["key"] != "bedtime" for s in c.get("/stats/streaks").json()["streaks"])
print("bedtime ok")
