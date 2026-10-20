"""The journal: Gemini's reading is checked against what exists, saved items go on the day (check-in still
wins), skills unlock and level up, and deleting an entry takes it all back. Gemini itself is faked."""
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import SubClass, User
from app.services import gemini


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "diary-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    c.patch("/profile", json={"timezone": "UTC"})
    return c


class Answer:
    status_code = 200

    def __init__(self, items):
        self.text = json.dumps({"items": items})

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self.text}]}}]}


answer = []
asked = []
gemini.ask_models = lambda parts, schema, temperature=0.2: asked.append(parts[0]["text"]) or Answer(answer)

c, other = client("diary@example.com"), client("nosy@example.com")
today = datetime.now(timezone.utc).date().isoformat()
day_log = lambda: c.get(f"/daily-logs/{today}").json()

# Without a key the reader is off; nothing else changes
settings.gemini_api_key = None
assert c.post("/journal/read", json={"text": "Ran 5 km"}).status_code == 422
settings.gemini_api_key = "test"

assert c.post("/paths/writer").status_code in (200, 201)
with SessionLocal() as db:
    uid = db.scalar(select(User.id).where(User.email == "diary@example.com"))
    words = db.scalar(select(SubClass).where(SubClass.user_id == uid, SubClass.template_key == "words")).id

text = "Slept 7.5 hours, wrote 800 words, played guitar for half an hour, then 45 min of beekeeping. Felt good."
answer[:] = [
    {"kind": "field", "target": "sleep.hours", "value": 7.5, "evidence": "Slept 7.5 hours"},
    {"kind": "field", "target": "mind.mood", "value": 4, "evidence": "Felt good"},
    {"kind": "sub", "target": str(words), "value": 800, "evidence": "wrote 800 words"},
    {"kind": "skill", "target": "guitar", "value": 30, "evidence": "played guitar"},
    {"kind": "skill", "target": "guitar", "value": 0, "evidence": "guitar"},  # mentioned twice: one practice
    {"kind": "new_skill", "target": "beekeeping", "name": "Beekeeping", "icon": "🐝", "area": "outdoors", "value": 45, "evidence": "beekeeping"},
    # made up: dropped
    {"kind": "field", "target": "body.nonsense", "value": 1, "evidence": "x"},
    {"kind": "field", "target": "screen.unlocks", "value": 50, "evidence": "x"},  # the phone's, not the journal's
    {"kind": "field", "target": "mind.mood", "value": 9, "evidence": "x"},  # out of range
    {"kind": "sub", "target": "99999", "value": 3, "evidence": "x"},
    {"kind": "skill", "target": "time_travel", "value": 10, "evidence": "x"},
]
read = c.post("/journal/read", json={"text": text})
assert read.status_code == 200, read.text
items = read.json()["items"]
by = {(i["type"], i["target"]): i for i in items}
assert set(by) == {("field", "sleep.hours"), ("field", "mind.mood"), ("sub", str(words)), ("skill", "guitar"), ("skill", "my_beekeeping")}, set(by)
assert by[("skill", "guitar")]["unlocks"] and by[("skill", "guitar")]["label"] == "Guitar" and by[("skill", "guitar")]["value"] == 30
assert by[("skill", "my_beekeeping")]["custom"] and by[("skill", "my_beekeeping")]["icon"] == "🐝"
assert by[("sub", str(words))]["label"] == "Words written" and by[("field", "mind.mood")]["evidence"] == "Felt good"
assert "Words written" in asked[-1] and "guitar: Guitar" in asked[-1] and text in asked[-1]  # the prompt knows your trackers
assert c.get("/daily-logs/" + today).status_code == 404  # reading saves nothing

# Save it, without the mood (you can remove items on the review card)
kept = [i for i in items if i["target"] != "mind.mood"]
saved = c.post("/journal", json={"text": text, "items": kept})
assert saved.status_code == 201, saved.text
assert {u["key"] for u in saved.json()["unlocked"]} == {"guitar", "my_beekeeping"}
first = saved.json()["entry"]["id"]
log = day_log()
assert log["journal"] == {"sleep": {"hours": 7.5}, "custom": {str(words): 800}, "skills": {"guitar": 30, "my_beekeeping": 45}}, log["journal"]
assert log["merged"]["sleep"]["hours"] == 7.5 and log["manual"] == {}

level = c.get("/stats/level").json()
assert level["sources"]["skills"] == 25 * 2 + (10 + 10) + (10 + 15), level["sources"]
reasons = [t["reason"] for t in level["today"]]
assert "🎸 Guitar" in reasons and "Skill found: Beekeeping" in reasons and "Check-in" in reasons, reasons  # a journal day is a checked-in day

# A second entry: amounts add up, sleep keeps the latest; a typed check-in still wins
answer[:] = [
    {"kind": "skill", "target": "guitar", "value": 20, "evidence": "more guitar"},
    {"kind": "field", "target": "sleep.hours", "value": 8, "evidence": "actually 8h"},
    {"kind": "sub", "target": str(words), "value": 200, "evidence": "200 more words"},
    {"kind": "field", "target": "mind.mood", "value": 5, "evidence": "great"},
]
items = c.post("/journal/read", json={"text": "More guitar, actually 8h sleep, 200 more words, great"}).json()["items"]
assert not next(i for i in items if i["target"] == "guitar")["unlocks"]  # already found
second = c.post("/journal", json={"text": "More guitar…", "items": items}).json()["entry"]["id"]
log = day_log()
assert log["journal"]["skills"]["guitar"] == 50 and log["journal"]["sleep"]["hours"] == 8 and log["journal"]["custom"][str(words)] == 1000, log["journal"]
c.put(f"/daily-logs/{today}", json={"mind": {"mood": 2}})
assert day_log()["merged"]["mind"]["mood"] == 2  # the check-in beats the journal

# The Discover tree: found skills with their practice, the rest only as hints
tree = c.get("/skills").json()
music = next(a for a in tree["areas"] if a["key"] == "music")
guitar = next(s for s in music["found"] if s["key"] == "guitar")
assert guitar["minutes"] == 50 and guitar["days"] == 1 and guitar["level"] >= 1 and guitar["xp"] == 25 + 10 + 16, guitar
assert len(music["hidden"]) == music["total"] - 1 and all(set(h) == {"hint"} for h in music["hidden"])
assert tree["found"] == 1 and tree["own"] == 1 and tree["total"] >= 150, (tree["found"], tree["own"], tree["total"])
outdoors = next(a for a in tree["areas"] if a["key"] == "outdoors")
assert [s["name"] for s in outdoors["found"]] == ["Beekeeping"]

# Entries list, newest first; nobody else can delete them
listed = c.get("/journal").json()
assert [e["id"] for e in listed] == [second, first] and listed[1]["items"][0]["label"]
assert other.delete(f"/journal/{first}").status_code == 404
assert other.get("/journal").json() == []

# Deleting the first entry: Beekeeping hides again, Guitar stays (the second entry plays it too)
assert c.delete(f"/journal/{first}").status_code == 204
log = day_log()
assert log["journal"]["skills"] == {"guitar": 20} and log["journal"]["custom"][str(words)] == 200, log["journal"]
tree = c.get("/skills").json()
assert tree["own"] == 0 and tree["found"] == 1
assert c.delete(f"/journal/{second}").status_code == 204
log = day_log()
assert log["journal"] == {} and log["manual"] == {"mind": {"mood": 2}}
assert c.get("/skills").json()["found"] == 0

# Days: not in the future, not too far back
tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
assert c.post("/journal", json={"text": "x", "day": tomorrow, "items": []}).status_code == 400
yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
answer[:] = [{"kind": "skill", "target": "chess", "value": 0, "evidence": "chess"}]
items = c.post("/journal/read", json={"text": "Chess yesterday", "day": yesterday}).json()["items"]
entry = c.post("/journal", json={"text": "Chess yesterday", "day": yesterday, "items": items}).json()["entry"]
assert entry["day"] == yesterday and entry["items"][0]["value"] == 20  # no time given: 20 minutes
assert c.get(f"/daily-logs/{yesterday}").json()["journal"] == {"skills": {"chess": 20}}
print("journal ok")
