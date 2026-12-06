"""The books for the newer paths: their logs (drawn by the app from forms), what each feeds, and the
Deep Work book running on the work timer."""
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import User, UserBook

c = TestClient(app)
c.headers["Authorization"] = "Bearer " + c.post("/auth/register", json={"email": "library@example.com", "password": "lib-password-1"}).json()["access_token"]
c.patch("/profile", json={"timezone": "UTC"})
today = datetime.now(timezone.utc).date().isoformat()


def give(*keys):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "library@example.com"))
        for key in keys:
            db.add(UserBook(user_id=user.id, book_key=key, via="level", unlocked_at=datetime.now(timezone.utc), chapters_read={}))
        db.commit()


def merged():
    r = c.get(f"/daily-logs/{today}")
    return r.json()["merged"] if r.status_code == 200 else {}


def sub_id(name):
    return str(next(s for k in c.get("/sub-classes").json()["classes"] for s in k["sub_classes"] if s["name"] == name)["id"])


def log(book, kind, data):
    r = c.post(f"/books/{book}/entries", json={"kind": kind, "data": data})
    assert r.status_code == 201, r.text
    return r.json()


# The newer books are there, locked, with what opens them
books = {b["key"]: b for b in c.get("/books").json()["books"] if not b["study"]}
assert len(books) == 18 and books["run_log"]["unlock"] == "Runner LV 1 or Athlete LV 2", books["run_log"]
assert "Connector LV 1" in books["calling_home"]["unlock"] and "Language Learner LV 1" in books["spaced_repetition"]["unlock"]

for path in ("runner", "weight_loss", "language"):
    c.post(f"/paths/{path}")
give("run_log", "weigh_in", "language_log", "money_diary", "sleep_diary", "spaced_repetition", "deep_work")

# Run Log: the form, a run feeding the distance and the Runner's runs
detail = c.get("/books/run_log").json()
form = detail["forms"][0]
assert form["kind"] == "run" and [f["name"] for f in form["fields"]] == ["km", "minutes", "effort", "note"] and form["fields"][0]["type"] == "num"
assert c.post("/books/run_log/entries", json={"kind": "run", "data": {"km": 5, "minutes": 30, "effort": 6}}).status_code == 400
detail = log("run_log", "run", {"km": 5.2, "minutes": 31, "effort": 2, "note": "Easy loop"})
assert detail["entries"][0]["line"] == "🏃 5.2 km · 31 min · 5:58/km · effort 2/5 · Easy loop", detail["entries"][0]["line"]
day = merged()
assert day["body"]["run_km"] == 5.2 and day["custom"][sub_id("Runs a week")] == 1, day

# Weigh-In: the weight is set (not added), and the weekly weigh-in ticks
log("weigh_in", "weigh", {"kg": 82.5})
log("weigh_in", "weigh", {"kg": 82.1})
day = merged()
assert day["body"]["weight_kg"] == 82.1 and day["custom"][sub_id("Weekly weigh-in")] is True, day

# Language Logbook: speaking counts a session, listening counts minutes of input, new words add up
log("language_log", "practice", {"minutes": 15, "what": "speaking", "new_words": 8})
log("language_log", "practice", {"minutes": 30, "what": "listening"})
day = merged()
assert day["custom"][sub_id("Speaking practice")] == 1 and day["custom"][sub_id("Listening and watching")] == 30
assert day["custom"][sub_id("New words")] == 8

# Spaced repetition reviews count for the Language Learner's spaced review too
card = log("spaced_repetition", "card", {"front": "hola", "back": "hello"})["entries"][0]
c.post(f"/books/spaced_repetition/entries/{card['id']}/review", json={"remembered": True})
assert merged()["custom"][sub_id("Spaced review")] == 1

# Sleep Diary: times are checked
assert c.post("/books/sleep_diary/entries", json={"kind": "night", "data": {"bed": "25:00", "wake": "07:00", "quality": 4, "screens_off": "yes"}}).status_code == 400
assert log("sleep_diary", "night", {"bed": "23:10", "wake": "07:05", "quality": 4, "screens_off": "yes"})["entries"][0]["line"].startswith("🌙 23:10 → 07:05")

# The Deep Work book runs on the work timer: started from the book, rated, one deep-work number
started = (datetime.now(timezone.utc) - timedelta(minutes=50)).isoformat()
if datetime.now(timezone.utc).hour < 1:
    started = datetime.combine(date.fromisoformat(today), datetime.min.time(), timezone.utc).isoformat()
view = c.post("/work", json={"kind": "deep", "source": "book", "note": "Chapter draft", "started_at": started}).json()
assert view["active"]["source"] == "book"
view = c.post(f"/work/{view['active']['id']}/stop", json={"quality": 4}).json()
done = view["history"][0]
assert done["source"] == "book" and done["quality"] == 4, done
c.post("/work/log", json={"kind": "deep", "minutes": 30})  # and one from the plain timer
assert merged()["work"]["deep"] >= 0.8  # both count, together
deep_book = next(b for b in c.get("/books").json()["books"] if b["key"] == "deep_work")
assert deep_book["used_today"] and deep_book["practice_days"] == 1, deep_book
print("book library ok")
