"""Study books: free from the start, lessons unlock their cards, Anki-style scheduling, listening and
reviewing grow the book's skill (Science) and leaves, chapter tests."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import StudyCard, User
from app.services import study as study_service
from app.services.study import schedule

KEY = "technology_1965"


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "study-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    c.patch("/profile", json={"timezone": "UTC"})
    return c


today = datetime.now(timezone.utc).date()

# Scheduling, like Anki: new cards, then intervals that grow with the ease; a miss starts over
assert schedule(None, 2.5, 1) == (0, 2.5) and schedule(None, 2.5, 3) == (1, 2.5) and schedule(None, 2.5, 4) == (4, 2.5)
assert schedule(0, 2.5, 3) == (1, 2.5)
assert schedule(1, 2.5, 3) == (3, 2.5) and schedule(3, 2.5, 3) == (8, 2.5)
hard, good, easy = schedule(10, 2.5, 2), schedule(10, 2.5, 3), schedule(10, 2.5, 4)
assert hard[0] < good[0] < easy[0] and hard[1] == 2.35 and easy[1] == 2.65, (hard, good, easy)
assert schedule(10, 2.5, 1) == (0, 2.3) and schedule(10, 1.3, 1)[1] == 1.3
assert schedule(300, 2.5, 4)[0] == 365

c = client("student@example.com")

# Free: on the shelf and yours from the start, without a path level
books = c.get("/books").json()["books"]
tech = next(b for b in books if b["key"] == KEY)
assert tech["unlocked"] and tech["study"] and tech["unlock"] == "Free" and tech["chapters_total"] == 14, tech
assert not next(b for b in books if b["key"] == "deep_work")["unlocked"]

plan = c.get(f"/study/{KEY}").json()
assert plan["progress"]["lessons"] == 97 and plan["progress"]["cards"] == len(study_service.STUDY[KEY].cards), plan["progress"]
assert plan["next_lesson"]["id"] == "c00l01" and plan["today"]["due"] == 0 and plan["today"]["new"] == 0
assert not plan["skill"]["found"] and plan["skill"]["name"] == "Science"
# The audio is kept with the book: served by this server, with seeking (Range), no sign-in needed
assert plan["audio_ready"] and plan["chapters"][1]["audio"]["url"] == f"http://testserver/study/{KEY}/audio/ch01.mp3", plan["chapters"][1]["audio"]
assert plan["chapters"][1]["audio"]["seconds"] > 700
behind_proxy = c.get(f"/study/{KEY}", headers={"x-forwarded-proto": "https", "host": "api.example.com"}).json()
assert behind_proxy["chapters"][1]["audio"]["url"] == f"https://api.example.com/study/{KEY}/audio/ch01.mp3"
mp3 = TestClient(app).get(f"/study/{KEY}/audio/ch01.mp3", headers={"Range": "bytes=1000-1999"})
assert mp3.status_code == 206 and len(mp3.content) == 1000 and mp3.headers["content-type"] == "audio/mpeg", mp3.headers
assert TestClient(app).get(f"/study/{KEY}/audio/book.json").status_code == 404
assert TestClient(app).get(f"/study/{KEY}/audio/ch99.mp3").status_code == 404

chapter = c.get(f"/study/{KEY}/chapters/1").json()
assert chapter["title"] == "The machine and its parts" and len(chapter["lessons"]) == 10
first = chapter["lessons"][0]
assert first["start"] == 0 and first["end"] > 0 and any("figure" in b for b in first["blocks"]) and any("now" in b for b in first["blocks"])
assert all(card["lesson"].startswith("c01") for card in chapter["cards"]) and len(chapter["cards"]) >= 30
assert c.get(f"/study/{KEY}/chapters/99").status_code == 404 and c.get("/study/nope").status_code == 404

# No cards before a lesson is done; you can't review its cards yet
assert c.get(f"/study/{KEY}/queue").json()["cards"] == []
card_id = chapter["cards"][0]["id"]
assert c.post(f"/study/{KEY}/cards/{card_id}/review", json={"grade": 3}).status_code == 400

# Finishing lessons: cards join (up to the day's allowance), the skill is found, the chapter is read once all are done
for lesson in chapter["lessons"]:
    plan = c.post(f"/study/{KEY}/lessons/{lesson['id']}", json={"done": True}).json()
assert plan["progress"]["lessons_done"] == 10 and plan["progress"]["chapters_read"] == 1 and plan["chapters"][1]["read"]
assert plan["skill"]["found"] and plan["next_lesson"]["id"] == "c00l01"
assert plan["today"]["new"] == 15 and plan["today"]["new_waiting"] == len(chapter["cards"]), plan["today"]
assert c.post(f"/study/{KEY}/lessons/c99l01", json={"done": True}).status_code == 404

queue = c.get(f"/study/{KEY}/queue").json()
assert len(queue["cards"]) == 15 and all(x["new"] for x in queue["cards"]) and queue["cards"][0]["id"] == "c01l01-1"
assert queue["cards"][0]["next"] == {"again": 0, "hard": 1, "good": 1, "easy": 4}

# Reviewing: Again comes back today, Good tomorrow; the day counts reviews and time
r = c.post(f"/study/{KEY}/cards/c01l01-1/review", json={"grade": 1, "seconds": 12}).json()
assert r["again_today"] and r["interval"] == 0
r = c.post(f"/study/{KEY}/cards/c01l01-1/review", json={"grade": 3, "seconds": 900}).json()  # looked away: capped
assert r["interval"] == 1 and r["due"] == (today + timedelta(days=1)).isoformat()
for x in queue["cards"][1:6]:
    assert c.post(f"/study/{KEY}/cards/{x['id']}/review", json={"grade": 3, "seconds": 20}).status_code == 200
assert c.post(f"/study/{KEY}/cards/c01l01-2/review", json={"grade": 5}).status_code == 422
queue = c.get(f"/study/{KEY}/queue").json()
assert len(queue["cards"]) == 15 - 6 and not any(x["id"] == "c01l01-1" for x in queue["cards"])  # 6 new used today

# Lowering the allowance: no more new cards today
plan = c.patch(f"/study/{KEY}", json={"new_per_day": 5}).json()
assert plan["today"]["new"] == 0 and c.get(f"/study/{KEY}/queue").json()["cards"] == []
assert c.patch(f"/study/{KEY}", json={"new_per_day": 500}).status_code == 400

# Listening: minutes and where the audio stopped
assert c.post(f"/study/{KEY}/time", json={"listen": 600, "read": 120, "position": {"chapter": 1, "t": 245.5}}).status_code == 200
assert c.post(f"/study/{KEY}/time", json={"listen": 10, "position": {"chapter": 40, "t": 1}}).status_code == 400
plan = c.get(f"/study/{KEY}").json()
assert plan["position"] == {"chapter": 1, "t": 245.5}
assert plan["today"]["reviews"] == 7 and plan["today"]["minutes"] == round((600 + 10 + 120 + 12 + 120 + 5 * 20) / 60), plan["today"]
assert plan["streak"] == 1 and plan["totals"]["listen_minutes"] == 10

# A chapter test: best and last score. A chapter's cards, or the whole book's from finished lessons
test = c.get(f"/study/{KEY}/tests?chapter=1").json()
assert test["title"] == "The machine and its parts" and len(test["cards"]) == len(chapter["cards"])
assert {x["lesson"][:3] for x in c.get(f"/study/{KEY}/tests").json()["cards"]} == {"c01"}
assert c.get(f"/study/{KEY}/tests?chapter=30").status_code == 404
plan = c.post(f"/study/{KEY}/tests", json={"chapter": 1, "total": 20, "right": 15, "seconds": 300}).json()
plan = c.post(f"/study/{KEY}/tests", json={"chapter": 1, "total": 20, "right": 10, "seconds": 300}).json()
assert plan["chapters"][1]["test"]["best"] == 75 and plan["chapters"][1]["test"]["last"] == 50 and plan["chapters"][1]["test"]["times"] == 2
assert c.post(f"/study/{KEY}/tests", json={"chapter": 1, "total": 5, "right": 6}).status_code == 400

# The tree: Science is a branch, practised today, and the minutes grow leaves; chapter 1 adds its own
tree = c.get("/skills/tree").json()
mind = next(a for a in tree["areas"] if a["key"] == "mind")
science = next(s for s in mind["skills"] if s["key"] == "science")
assert science["today"] and science["minutes"] >= 20 and tree["leaves"]["chapters"] == 1 and tree["leaves"]["fresh"], tree
level = c.get("/stats/level").json()
assert any("Science" in item["reason"] for item in level["today"]) and any("chapter 2" in item["reason"] for item in level["today"]), level["today"]

# Taking a lesson back: the chapter is no longer read, its cards stay where they are
plan = c.post(f"/study/{KEY}/lessons/c01l10", json={"done": False}).json()
assert plan["progress"]["lessons_done"] == 9 and not plan["chapters"][1]["read"]

# A card due later shows up on its day: move one back in time
with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == "student@example.com"))
    row = db.scalar(select(StudyCard).where(StudyCard.user_id == user.id, StudyCard.card_id == "c01l01-1"))
    row.due = today - timedelta(days=1)
    db.commit()
queue = c.get(f"/study/{KEY}/queue").json()
assert queue["due"] == 1 and queue["cards"][0]["id"] == "c01l01-1" and queue["cards"][0]["next"]["good"] == 3, queue["cards"][:1]

# Someone else's progress is their own
other = client("other-student@example.com")
assert other.get(f"/study/{KEY}").json()["progress"]["lessons_done"] == 0

print("study tests passed")
