"""Reels: your own daily budget (the Focus streak follows it), yesterday's reels still cost a little
today, and the insights compare your own days."""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)
token = c.post("/auth/register", json={"email": "scroll@example.com", "password": "reel-password-1"}).json()["access_token"]
c.headers["Authorization"] = f"Bearer {token}"
today = date.today()
day = lambda back: (today - timedelta(days=back)).isoformat()

# The budget: 30 min until you choose; 5-240
assert c.get("/profile").json()["reels_budget"] == 30
assert c.patch("/profile", json={"reels_budget": 2}).status_code == 422
assert c.patch("/profile", json={"reels_budget": 20}).json()["reels_budget"] == 20
c.delete("/customize")  # resetting the stats keeps it
assert c.get("/profile").json()["reels_budget"] == 20
focus = next(s for s in c.get("/stats/streaks").json()["streaks"] if s["key"] == "focus")
assert focus["rule"] == "reels under 20 min", focus

# Two hours of reels yesterday: today's Mental Power pays half of yesterday's penalty (14 / 2)
c.post("/daily-logs/batch?source=auto", json={"days": [{"date": day(1), "screen": {"short_video_min": 120}}]})
c.put(f"/daily-logs/{day(0)}", json={"sleep": {"hours": 8}})
mp = next(s for s in c.get("/stats/character").json()["stats"] if s["code"] == "MP")
drains = {p["name"]: p["points"] for p in mp["penalties"]}
assert drains.get("Reels yesterday") == 7.0, drains

# Two weeks, alternating: low-reels days have more deep work, and the day after them a better mood
days = []
for back in range(20, 6, -1):
    low = back % 2 == 0
    after_low = (back + 1) % 2 == 0  # the day before was a low-reels day
    days.append({"date": day(back), "screen": {"short_video_min": 10 if low else 90},
                 "work": {"total": 6, "deep": 3 if low else 1}, "mind": {"mood": 4 if after_low else 2}})
c.post("/daily-logs/batch", json={"days": days})
view = c.get("/stats/insights").json()
found = {f["key"]: f for f in view["findings"]}
assert view["budget"] == 20 and "reels_deep" in found and "reels_mood" in found, view
deep = found["reels_deep"]
assert deep["a"]["value"] == 3 and deep["b"]["value"] == 1 and deep["better"] == "a" and deep["a"]["days"] >= 4, deep
mood = found["reels_mood"]
assert mood["a"]["value"] == 4 and mood["b"]["value"] == 2 and mood["better"] == "a", mood
assert "60+ min of reels" in deep["text"] and "under your 20 min" in deep["text"], deep["text"]

# A new account has nothing to compare yet, and is told what to log
fresh = TestClient(app)
fresh.headers["Authorization"] = "Bearer " + fresh.post("/auth/register", json={"email": "new-scroll@example.com", "password": "reel-password-1"}).json()["access_token"]
empty = fresh.get("/stats/insights").json()
assert empty["findings"] == [] and len(empty["needs"]) == 3, empty
print("reels ok:", deep["text"], "|", mood["text"])
