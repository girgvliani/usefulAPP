"""Wellbeing: the WHO-5 check, mood / energy / stress in the check-in, the private Wellbeing stat."""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "well-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


c, friend = client("feel@example.com"), client("friend-of-feel@example.com")
today = date.today()
day = lambda back: (today - timedelta(days=back)).isoformat()

view = c.get("/wellbeing").json()
assert len(view["questions"]) == 5 and len(view["answers"]) == 6 and view["due"] and view["last"] is None, view

# Out-of-range or incomplete answers are refused
assert c.post("/wellbeing", json={"answers": [5, 5, 5, 5]}).status_code == 422
assert c.post("/wellbeing", json={"answers": [5, 5, 5, 5, 6]}).status_code == 422

# 3+4+2+3+4 = 16 → 64/100, then not due again for a week; retaken today it replaces the first
view = c.post("/wellbeing", json={"answers": [3, 4, 2, 3, 4]}).json()
assert view["last"]["score"] == 64 and view["last"]["band"] == "good" and not view["due"], view["last"]
view = c.post("/wellbeing", json={"answers": [1, 1, 2, 1, 1]}).json()
assert view["last"]["score"] == 24 and view["last"]["band"] == "very_low" and len(view["history"]) == 1, view

# Mood, energy and stress in the check-in (1-5); 0 or 6 refused
assert c.put(f"/daily-logs/{day(0)}", json={"mind": {"mood": 6}}).status_code == 422
for b, (mood, energy, stress) in enumerate([(4, 4, 2), (3, 3, 3), (5, 4, 1)]):
    assert c.put(f"/daily-logs/{day(b)}", json={"mind": {"mood": mood, "energy": energy, "stress": stress}}).status_code == 200
fields = {f["key"]: f for f in c.get("/daily-logs/fields").json()["fields"] if f["section"] == "mind"}
assert fields["mood"]["kind"] == "rating" and fields["stress"]["feeds"] == ["WB"], fields["mood"]

# The Wellbeing stat in Mental: WHO-5 24/100 (0.24), mood 4.0 (0.75), energy 3.67, calm (stress 2.0 → 0.75)
sheet = c.get("/stats/character").json()
wb = next(s for s in sheet["stats"] if s["code"] == "WB")
parts = {p["name"]: p["score"] for p in wb["components"]}
assert round(parts["Wellbeing check (WHO-5)"], 2) == 0.24 and parts["Mood (7 days)"] == 0.75 and parts["Calm (7 days)"] == 0.75, parts
assert wb["score"] is not None
mental = next(cat for cat in sheet["categories"] if cat["key"] == "mental")
assert "WB" in mental["stats"], mental

# Friends never see it: not in their stats, and how you feel doesn't move what they see
c.patch("/friends/sharing", json={"stats": True})
friend.post("/friends/requests", json={"code": c.get("/friends").json()["code"]})
c.post(f"/friends/requests/{c.get('/friends').json()['incoming'][0]['request_id']}/accept")
seen = next(f for f in friend.get("/friends/leaderboard").json() if not f["me"])
assert all(s["code"] != "WB" for s in seen["stats"]["stats"]), seen["stats"]["stats"]
before = next(cat["score"] for cat in seen["stats"]["categories"] if cat["key"] == "mental")
c.post("/wellbeing", json={"answers": [5, 5, 5, 5, 5]})
seen = next(f for f in friend.get("/friends/leaderboard").json() if not f["me"])
assert next(cat["score"] for cat in seen["stats"]["categories"] if cat["key"] == "mental") == before
print("wellbeing ok:", wb["score"], parts)
