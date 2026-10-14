"""The work timer: start/stop like a fast, sessions fill the day's hours worked and deep hours (and
Businessman's Revenue work for paid projects), a typed check-in value still wins."""
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "work-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    c.patch("/profile", json={"timezone": "UTC"})  # so "today" is the same here and on the server
    return c


c, other = client("worker@example.com"), client("other@example.com")
utc = lambda **kw: (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()
today = datetime.now(timezone.utc).date()
day = lambda back: (today - timedelta(days=back)).isoformat()
work_of = lambda d: (c.get(f"/daily-logs/{d}").json().get("merged") or {}).get("work", {}) if c.get(f"/daily-logs/{d}").status_code == 200 else {}

view = c.get("/work").json()
assert view["active"] is None and len(view["week"]) == 7 and view["deep_share"] is None, view

# Started an hour and a half ago, then stopped: 1.5 h worked, all of it deep
if datetime.now(timezone.utc).hour < 2:  # just after midnight a 90-minute session would start yesterday
    started = datetime.combine(today, datetime.min.time(), timezone.utc).isoformat()
    expected = None
else:
    started, expected = utc(minutes=90), 1.5
view = c.post("/work", json={"kind": "deep", "started_at": started, "note": "Paper draft"}).json()
assert view["active"]["kind"] == "deep" and view["active"]["note"] == "Paper draft", view["active"]
assert c.post("/work", json={"kind": "shallow"}).status_code == 409  # one at a time
session = view["active"]["id"]
view = c.post(f"/work/{session}/stop").json()
assert view["active"] is None and view["today"][0]["minutes"] >= 1
hours = work_of(day(0))
if expected:
    assert hours == {"total": 1.5, "deep": 1.5}, hours
first_total = hours["total"]

# Thirty shallow minutes logged afterwards: hours worked go up, deep stays
view = c.post("/work/log", json={"kind": "shallow", "minutes": 30}).json()
hours = work_of(day(0))
assert hours["total"] == round(first_total + 0.5, 2) and hours["deep"] == first_total, hours
assert view["today_minutes"] == round(first_total * 60) + 30 and 0 < view["deep_share"] < 1, view

# The deep session was really shallow: deep hours follow
c.patch(f"/work/{session}", json={"kind": "shallow"})
assert work_of(day(0))["deep"] == 0

# Yesterday, logged with a project
project = c.post("/projects", json={"name": "Client site", "value": 500, "deadline": day(-30)}).json()
assert c.post("/work/log", json={"kind": "deep", "minutes": 60, "day": day(1), "project_id": project["id"]}).status_code == 201
assert work_of(day(1)) == {"total": 1.0, "deep": 1.0}, work_of(day(1))
assert c.get("/work").json()["projects"][0]["name"] == "Client site"

# Businessman: hours on a paid project count as Revenue work
c.post("/paths/businessman")
revenue = next(s for k in c.get("/sub-classes").json()["classes"] for s in k["sub_classes"] if s["name"] == "Revenue work")
c.post("/work/log", json={"kind": "deep", "minutes": 120, "day": day(2), "project_id": project["id"]})
log = c.get(f"/daily-logs/{day(2)}").json()
assert log["merged"]["custom"][str(revenue["id"])] == 2.0 and log["manual"] == {}, log  # the phone side, not the check-in

# A value typed in the check-in wins over the timer's
c.put(f"/daily-logs/{day(1)}", json={"work": {"total": 5}})
assert work_of(day(1)) == {"total": 5, "deep": 1.0}, work_of(day(1))

# Deleting a day's only session takes its hours away again
only = next(s for s in c.get("/work").json()["history"] if s["day"] == day(2))
c.delete(f"/work/{only['id']}")
assert c.get(f"/daily-logs/{day(2)}").status_code == 404  # nothing else was logged that day

# Mistakes are refused
assert c.post("/work", json={"started_at": utc(minutes=-30)}).status_code == 400  # in the future
assert c.post("/work", json={"project_id": 999999}).status_code == 404
assert other.post("/work/log", json={"minutes": 10, "project_id": project["id"]}).status_code == 404  # not their project
assert c.post("/work/log", json={"minutes": 10, "day": day(-1)}).status_code == 400
assert other.delete(f"/work/{session}").status_code == 404

# Deep work earns XP and counts in Mental Power, with its share of the hours worked
c.post("/work/log", json={"kind": "deep", "minutes": 120})
level = c.get("/stats/level").json()
assert any(t["reason"] == "Deep work" for t in level["today"]), level["today"]
sheet = c.get("/stats/character").json()
mp = next(s for s in sheet["stats"] if s["code"] == "MP")
share = next(p for p in mp["components"] if p["name"] == "Deep share")
assert share["score"] is not None, share
print("work ok:", work_of(day(0)), share["note"])
