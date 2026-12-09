"""Study books: cards you write yourself (they join the reviews straight away, outside the new-cards
allowance, and count in the chapter's cards and tests), and the morning tip putting today's cards first."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import StudyCard, User

KEY = "technology_1965"


def client(email):
    c = TestClient(app)
    token = c.post("/auth/register", json={"email": email, "password": "study-password-1"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    c.patch("/profile", json={"timezone": "UTC"})
    return c


today = datetime.now(timezone.utc).date()
c = client("own-cards@example.com")

# Nothing to practise yet: the morning tip is the usual biggest gain
tip = c.get("/stats/tip").json()
assert tip["when"] == "morning" and not tip["title"].startswith("🧠") and "study" not in tip, tip

# Writing cards: on a chapter or on the whole book; both sides needed, the chapter must exist
assert c.get(f"/study/{KEY}/my-cards").json()["cards"] == []
first = c.post(f"/study/{KEY}/my-cards", json={"front": "  What did GOELRO stand for?  ", "back": "State Commission for the Electrification of Russia", "chapter": 0})
assert first.status_code == 201, first.text
first = first.json()
assert first["id"].startswith("me") and first["own"] and first["front"] == "What did GOELRO stand for?" and first["chapter"] == 0
assert first["due"] is None and first["reps"] == 0 and first["chapter_title"]
whole = c.post(f"/study/{KEY}/my-cards", json={"front": "Why read a 1965 encyclopedia?", "back": "To see how they thought then"}).json()
assert whole["chapter"] is None and whole["chapter_title"] is None
assert c.post(f"/study/{KEY}/my-cards", json={"front": " ", "back": "x"}).status_code == 400
assert c.post(f"/study/{KEY}/my-cards", json={"front": "x", "back": "y", "chapter": 14}).status_code == 400
assert c.post(f"/study/{KEY}/my-cards", json={"front": "x" * 1001, "back": "y"}).status_code == 400
assert c.post("/study/nope/my-cards", json={"front": "x", "back": "y"}).status_code == 404
mine = c.get(f"/study/{KEY}/my-cards").json()["cards"]
assert [x["id"] for x in mine] == [whole["id"], first["id"]]  # newest first
assert [x["id"] for x in c.get(f"/study/{KEY}/my-cards?chapter=0").json()["cards"]] == [first["id"]]

# They're in today's reviews straight away, without finishing a lesson
queue = c.get(f"/study/{KEY}/queue").json()
assert [x["id"] for x in queue["cards"]] == [first["id"], whole["id"]], queue
assert queue["new"] == 2 and queue["own_new"] == 2 and queue["cards"][0]["chapter"] == 0 and queue["cards"][0]["lesson_title"] is None
plan = c.get(f"/study/{KEY}").json()
assert plan["progress"]["own_cards"] == 2 and plan["today"]["new"] == 2 and plan["today"]["own_new"] == 2
assert plan["chapters"][0]["cards"]["own"] == 1 and plan["chapters"][0]["cards"]["total"] == 17 + 1, plan["chapters"][0]["cards"]

# The morning tip now puts them first, with the usual gain after
tip = c.get("/stats/tip").json()
assert tip["title"] == "🧠 2 cards to practise first, about 1 min", tip
assert tip["detail"].startswith("Technology and Production, 1965: 0 due, 2 new. Then: ") and tip["stat"] == "INT"
assert tip["study"] == [{"key": KEY, "due": 0, "new": 2, "cards": 2}] and tip["then"]["title"].startswith("💡")
assert c.get("/stats/tip?when=evening").json()["when"] == "evening"

# Reviewed like the book's cards; they don't use up the new-cards allowance
r = c.post(f"/study/{KEY}/cards/{first['id']}/review", json={"grade": 3, "seconds": 15}).json()
assert r["interval"] == 1 and r["due"] == (today + timedelta(days=1)).isoformat()
c.post(f"/study/{KEY}/cards/{whole['id']}/review", json={"grade": 1, "seconds": 15})
for lesson in c.get(f"/study/{KEY}/chapters/1").json()["lessons"]:
    c.post(f"/study/{KEY}/lessons/{lesson['id']}", json={"done": True})
queue = c.get(f"/study/{KEY}/queue").json()
assert queue["cards"][0]["id"] == whole["id"] and queue["due"] == 1  # missed today: back today, first
assert queue["new"] == 15 and queue["own_new"] == 0 and len(queue["cards"]) == 16, queue["new"]
assert c.post(f"/study/{KEY}/cards/me999999/review", json={"grade": 3}).status_code == 404
assert c.post(f"/study/{KEY}/cards/me/review", json={"grade": 3}).status_code == 404

# Tests: a chapter's test has your cards on it, the whole book's has all of yours
assert first["id"] in [x["id"] for x in c.get(f"/study/{KEY}/tests?chapter=0").json()["cards"]]
book_test = [x["id"] for x in c.get(f"/study/{KEY}/tests").json()["cards"]]
assert first["id"] in book_test and whole["id"] in book_test
assert c.get(f"/study/{KEY}/chapters/0").json()["cards"][-1]["id"] == first["id"]

# Editing keeps where the card stands; only the fields sent change; null moves it to the whole book
edited = c.patch(f"/study/{KEY}/my-cards/{first['id'][2:]}", json={"back": "GOELRO: the 1920 electrification plan"}).json()
assert edited["back"].startswith("GOELRO") and edited["front"] == "What did GOELRO stand for?" and edited["chapter"] == 0
assert edited["reps"] == 1 and edited["due"] == (today + timedelta(days=1)).isoformat()
assert c.patch(f"/study/{KEY}/my-cards/{first['id'][2:]}", json={"chapter": None}).json()["chapter"] is None
assert c.patch(f"/study/{KEY}/my-cards/{first['id'][2:]}", json={"front": ""}).status_code == 400

# Someone else can't see, review, change or delete them
other = client("own-cards-other@example.com")
assert other.get(f"/study/{KEY}/my-cards").json()["cards"] == []
assert other.post(f"/study/{KEY}/cards/{first['id']}/review", json={"grade": 3}).status_code == 404
assert other.patch(f"/study/{KEY}/my-cards/{first['id'][2:]}", json={"back": "x"}).status_code == 404
assert other.delete(f"/study/{KEY}/my-cards/{first['id'][2:]}").status_code == 404

# Deleting takes its schedule with it
assert c.delete(f"/study/{KEY}/my-cards/{first['id'][2:]}").status_code == 204
with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == "own-cards@example.com"))
    assert db.scalar(select(StudyCard).where(StudyCard.user_id == user.id, StudyCard.card_id == first["id"])) is None
assert [x["id"] for x in c.get(f"/study/{KEY}/my-cards").json()["cards"]] == [whole["id"]]
assert c.delete(f"/study/{KEY}/my-cards/{first['id'][2:]}").status_code == 404

print("study own cards tests passed")
