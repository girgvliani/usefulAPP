"""Study books: a whole book to listen to, read and learn by heart, at your own pace.

The content is app/content/study/<key>/: book.json (chapters of short lessons, each with its stretch of the
chapter's audio; scripts/import_study_book.py makes it) and cards.json (a few cards per lesson). The audio
is served from STUDY_AUDIO_BASE/<key>/<file> when that is set, otherwise by this server from the book's
audio/ folder (GET /study/<key>/audio/<file>).

- A study book is free: it's yours from the start, and it is one of the books (books.BOOKS), so finishing
  a chapter's lessons marks the chapter read (book XP, and leaves on the tree).
- Finishing a lesson adds its cards to the reviews, up to new_per_day new cards a day.
- Cards are scheduled the way Anki does it (SM-2): Again / Hard / Good / Easy and an ease per card.
- You can write your own cards for a book (study_own_cards), on one of its chapters or on the book as a
  whole. They are card "me<id>", join your reviews straight away (outside the new-cards-a-day allowance,
  since you chose to write them) and count in the chapter's cards and tests.
- Time listening, reading and reviewing is practice for the book's skill (Science for the 1965 book): it
  grows that branch of the tree, and as a mind skill it counts as learning, so it grows leaves too.
"""
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import StudyCard, StudyDay, StudyLesson, StudyOwnCard, User, UserBook

CONTENT = Path(__file__).parent.parent / "content" / "study"
NEW_PER_DAY = 15
MAX_NEW_PER_DAY = 100
START_EASE = 2.5
MIN_EASE = 1.3
MAX_INTERVAL = 365
MATURE_DAYS = 21  # a card you won't see for three weeks: you know it
NEW_INTERVALS = {1: 0, 2: 1, 3: 1, 4: 4}  # a new or missed card, by grade
MAX_SECONDS = 1800  # one report of listening or reading time
MAX_DAY_SECONDS = 6 * 3600
MAX_CARD_SECONDS = 120  # longer on one card: you looked away
MIN_PRACTICE_MINUTES = 1  # less on a day doesn't count as practising the skill
GRADES = {1: "again", 2: "hard", 3: "good", 4: "easy"}
OWN = "me"  # your own cards' ids: me<row id>
MAX_OWN_CARDS = 2000  # per book
MAX_CARD_TEXT = 1000  # characters on a side
SECONDS_PER_CARD = 20  # for "about N minutes" in the morning tip


@dataclass(frozen=True)
class StudyBook:
    key: str
    name: str
    icon: str
    skill: str
    blurb: str
    chapters: list[dict]
    cards: list[dict]  # in lesson order
    lessons: dict[str, int]  # lesson id → chapter index, in order


def _load() -> dict[str, StudyBook]:
    books = {}
    for folder in sorted(p for p in CONTENT.iterdir() if p.is_dir()) if CONTENT.exists() else []:
        if not (folder / "book.json").exists() or not (folder / "cards.json").exists():
            continue
        book = json.loads((folder / "book.json").read_text(encoding="utf-8"))
        cards = json.loads((folder / "cards.json").read_text(encoding="utf-8"))
        lessons = {lesson["id"]: ch["index"] for ch in book["chapters"] for lesson in ch["lessons"]}
        order = {lesson_id: i for i, lesson_id in enumerate(lessons)}
        unknown = {c["lesson"] for c in cards} - set(lessons)
        if unknown:
            raise ValueError(f"{folder.name}: cards for lessons that don't exist: {sorted(unknown)}")
        cards = sorted(cards, key=lambda c: (order[c["lesson"]], int(c["id"].rsplit("-", 1)[1])))
        books[book["key"]] = StudyBook(book["key"], book["name"], book["icon"], book["skill"], book["blurb"],
                                       book["chapters"], cards, lessons)
    return books


STUDY = _load()


# ---- Scheduling (pure) ------------------------------------------------------------------------

def schedule(interval: int | None, ease: float, grade: int) -> tuple[int, float]:
    """The next interval in days and the new ease after a grade. interval None: a new card; 0: one
    missed today. Like Anki: a missed card starts over and gets harder; Easy grows it fastest."""
    if interval is None or interval == 0:
        return NEW_INTERVALS[grade], ease
    if grade == 1:
        return 0, max(MIN_EASE, ease - 0.2)
    hard = max(interval + 1, round(interval * 1.2))
    good = max(hard + 1, int(interval * ease + 0.5))
    easy = max(good + 1, int(interval * ease * 1.3 + 0.5))
    if grade == 2:
        return min(MAX_INTERVAL, hard), max(MIN_EASE, ease - 0.15)
    if grade == 3:
        return min(MAX_INTERVAL, good), ease
    return min(MAX_INTERVAL, easy), ease + 0.15


def _preview(state: StudyCard | None) -> dict[str, int]:
    """What each button would do: {grade name: days}, for the buttons' labels"""
    interval = state.interval if state else None
    ease = state.ease if state else START_EASE
    return {name: schedule(interval, ease, grade)[0] for grade, name in GRADES.items()}


# ---- Rows ------------------------------------------------------------------------------------------

def get(key: str) -> StudyBook:
    book = STUDY.get(key)
    if book is None:
        raise LookupError("No such study book")
    return book


def _book_row(db: Session, user: User, book: StudyBook) -> UserBook:
    """Study books are free: the row is made the first time you open one"""
    from app.services import books
    row = books.owned(db, user).get(book.key)
    if row is None:
        from datetime import datetime, timezone
        row = UserBook(user_id=user.id, book_key=book.key, via="free", unlocked_at=datetime.now(timezone.utc),
                       chapters_read={}, study={})
        db.add(row)
        db.commit()
    return row


def _today(db: Session, user: User) -> date:
    from app.services import profiles
    return profiles.today(db, user)


def _day_row(db: Session, user: User, key: str, day: date) -> StudyDay:
    row = db.scalar(select(StudyDay).where(StudyDay.user_id == user.id, StudyDay.book_key == key, StudyDay.day == day))
    if row is None:
        row = StudyDay(user_id=user.id, book_key=key, day=day, listen_s=0, read_s=0, review_s=0, reviews=0, correct=0, new_cards=0)
        db.add(row)
    return row


def _done(db: Session, user: User, key: str) -> dict[str, date]:
    return {r.lesson_id: r.day for r in db.scalars(select(StudyLesson).where(StudyLesson.user_id == user.id, StudyLesson.book_key == key))}


def _states(db: Session, user: User, key: str) -> dict[str, StudyCard]:
    return {r.card_id: r for r in db.scalars(select(StudyCard).where(StudyCard.user_id == user.id, StudyCard.book_key == key))}


def _own_rows(db: Session, user: User, key: str) -> list[StudyOwnCard]:
    return list(db.scalars(select(StudyOwnCard).where(StudyOwnCard.user_id == user.id, StudyOwnCard.book_key == key)
                           .order_by(StudyOwnCard.id)))


def _own_card(row: StudyOwnCard) -> dict:
    """An own card in the same shape as the book's: no lesson, the chapter it's on (None: the whole book)"""
    return {"id": f"{OWN}{row.id}", "lesson": None, "chapter": row.chapter, "front": row.front, "back": row.back,
            "then_now": False, "own": True}


def _chapter_of(book: StudyBook, c: dict) -> int | None:
    return book.lessons[c["lesson"]] if c["lesson"] else c.get("chapter")


def _find_card(db: Session, user: User, book: StudyBook, card_id: str) -> dict | None:
    if card_id.startswith(OWN) and card_id[len(OWN):].isdigit():
        row = db.scalar(select(StudyOwnCard).where(StudyOwnCard.id == int(card_id[len(OWN):]),
                                                   StudyOwnCard.user_id == user.id, StudyOwnCard.book_key == book.key))
        return _own_card(row) if row else None
    return next((c for c in book.cards if c["id"] == card_id), None)


def _days(db: Session, user: User, key: str | None = None) -> list[StudyDay]:
    query = select(StudyDay).where(StudyDay.user_id == user.id)
    if key:
        query = query.where(StudyDay.book_key == key)
    return list(db.scalars(query.order_by(StudyDay.day)))


def _found_skill(db: Session, user: User, book: StudyBook, day: date) -> None:
    """Studying unlocks the book's skill, if it isn't already"""
    from app.services import skills
    skills.unlock(db, user, book.skill, day, None)


def new_per_day(row: UserBook) -> int:
    return (row.study or {}).get("new_per_day", NEW_PER_DAY)


# ---- Practice for the skill tree -----------------------------------------------------------------

def practice(db: Session, user: User) -> dict[str, dict[str, float]]:
    """{skill key: {day: minutes}}: listening, reading and reviewing, on the days with a minute or more"""
    out: dict[str, dict[str, float]] = {}
    for row in _days(db, user):
        book = STUDY.get(row.book_key)
        if book is None:
            continue
        per_day = out.setdefault(book.skill, {})
        day = row.day.isoformat()
        per_day[day] = per_day.get(day, 0) + (row.listen_s + row.read_s + row.review_s) / 60
    return {skill: {day: round(m, 1) for day, m in per_day.items() if m >= MIN_PRACTICE_MINUTES}
            for skill, per_day in out.items()}


# ---- Doing things -------------------------------------------------------------------------------

def set_lesson(db: Session, user: User, key: str, lesson_id: str, done: bool) -> None:
    """Finish a lesson (its cards join the reviews; the last one of a chapter marks the chapter read) or
    take it back"""
    book = get(key)
    if lesson_id not in book.lessons:
        raise LookupError("No such lesson")
    row = _book_row(db, user, book)
    today = _today(db, user)
    existing = db.scalar(select(StudyLesson).where(StudyLesson.user_id == user.id, StudyLesson.book_key == key,
                                                   StudyLesson.lesson_id == lesson_id))
    if done and existing is None:
        db.add(StudyLesson(user_id=user.id, book_key=key, lesson_id=lesson_id, day=today))
        _found_skill(db, user, book, today)
    elif not done and existing is not None:
        db.delete(existing)
    db.flush()
    finished = _done(db, user, key)
    chapter = book.lessons[lesson_id]
    complete = all(lid in finished for lid, ch in book.lessons.items() if ch == chapter)
    read = dict(row.chapters_read or {})
    if complete and str(chapter) not in read:
        read[str(chapter)] = today.isoformat()
    elif not complete:
        read.pop(str(chapter), None)
    row.chapters_read = read
    db.commit()


def queue(db: Session, user: User, key: str) -> dict:
    """Today's cards: the ones due (missed today first, then the oldest), then new ones from finished
    lessons, up to the day's allowance"""
    book = get(key)
    row = _book_row(db, user, book)
    today = _today(db, user)
    states = _states(db, user, key)
    done = _done(db, user, key)
    own = [_own_card(r) for r in _own_rows(db, user, key)]
    cards = book.cards + own
    order = {c["id"]: i for i, c in enumerate(cards)}
    due = sorted((c for c in cards if c["id"] in states and states[c["id"]].due <= today),
                 key=lambda c: (states[c["id"]].interval > 0, states[c["id"]].due, order[c["id"]]))
    own_book = {c["id"] for c in own}
    new_today = sum(1 for card_id, s in states.items() if s.first_day == today and card_id not in own_book)
    allowance = max(0, new_per_day(row) - new_today)
    waiting = [c for c in book.cards if c["lesson"] in done and c["id"] not in states]
    own_new = [c for c in own if c["id"] not in states]
    titles = {lesson["id"]: lesson["title"] for ch in book.chapters for lesson in ch["lessons"]}

    def card(c: dict) -> dict:
        state = states.get(c["id"])
        return {**_card_text(c), "chapter": _chapter_of(book, c), "lesson_title": titles.get(c["lesson"]),
                "new": state is None, "next": _preview(state)}

    return {"cards": [card(c) for c in due + own_new + waiting[:allowance]], "due": len(due),
            "new": min(allowance, len(waiting)) + len(own_new), "own_new": len(own_new),
            "new_waiting": len(waiting) + len(own_new), "new_per_day": new_per_day(row), "today": today.isoformat()}


def _card_text(c: dict) -> dict:
    return {"id": c["id"], "lesson": c["lesson"], "front": c["front"], "back": c["back"], "then_now": c.get("then_now", False),
            "own": c.get("own", False)}


def review(db: Session, user: User, key: str, card_id: str, grade: int, seconds: float) -> dict:
    """Grade a card 1-4 (Again, Hard, Good, Easy). Returns its new schedule and what the buttons would do
    next (a card missed today comes back today)."""
    book = get(key)
    card = _find_card(db, user, book, card_id)
    if card is None:
        raise LookupError("No such card")
    if grade not in GRADES:
        raise ValueError("The grade is 1 (again), 2 (hard), 3 (good) or 4 (easy)")
    _book_row(db, user, book)
    today = _today(db, user)
    state = db.scalar(select(StudyCard).where(StudyCard.user_id == user.id, StudyCard.book_key == key, StudyCard.card_id == card_id))
    if state is None and card["lesson"] is not None and card["lesson"] not in _done(db, user, key):
        raise ValueError("Finish the lesson first: its cards join your reviews then")
    is_new = state is None
    if is_new:
        state = StudyCard(user_id=user.id, book_key=key, card_id=card_id, interval=0, ease=START_EASE, reps=0, lapses=0,
                          due=today, first_day=today, last_day=today)
        db.add(state)
        interval, ease = schedule(None, START_EASE, grade)
    else:
        interval, ease = schedule(state.interval, state.ease, grade)
        if grade == 1 and state.interval > 0:
            state.lapses += 1
    state.interval, state.ease, state.reps = interval, round(ease, 2), state.reps + 1
    state.due, state.last_day = today + timedelta(days=interval), today
    day = _day_row(db, user, key, today)
    day.reviews += 1
    day.correct += int(grade > 1)
    day.new_cards += int(is_new)
    day.review_s += int(min(MAX_CARD_SECONDS, max(0, seconds)))
    _found_skill(db, user, book, today)
    db.commit()
    return {"id": card_id, "interval": interval, "due": state.due.isoformat(), "again_today": interval == 0, "next": _preview(state)}


def add_time(db: Session, user: User, key: str, listen: float, read: float, position: dict | None) -> None:
    """Seconds spent listening and reading since the last report, and where the audio stopped"""
    book = get(key)
    row = _book_row(db, user, book)
    today = _today(db, user)
    day = _day_row(db, user, key, today)
    room = lambda used: max(0, MAX_DAY_SECONDS - used)
    day.listen_s += int(min(MAX_SECONDS, room(day.listen_s), max(0, listen)))
    day.read_s += int(min(MAX_SECONDS, room(day.read_s), max(0, read)))
    if position is not None:
        chapter, t = position.get("chapter"), position.get("t")
        if not isinstance(chapter, int) or not 0 <= chapter < len(book.chapters) or not isinstance(t, (int, float)) or t < 0:
            raise ValueError("The position is a chapter index and seconds into its audio")
        row.study = {**(row.study or {}), "position": {"chapter": chapter, "t": round(float(t), 1)}}
    if listen >= 1 or read >= 1:
        _found_skill(db, user, book, today)
    db.commit()


def test_cards(db: Session, user: User, key: str, chapter: int | None) -> dict:
    """The cards to test: a chapter's (all of them, finished or not) or the whole book's from the lessons
    you've finished"""
    book = get(key)
    _book_row(db, user, book)
    if chapter is not None and not 0 <= chapter < len(book.chapters):
        raise LookupError("No such chapter")
    done = _done(db, user, key)
    cards = [c for c in book.cards if (book.lessons[c["lesson"]] == chapter if chapter is not None else c["lesson"] in done)]
    cards += [c for c in map(_own_card, _own_rows(db, user, key)) if chapter is None or c["chapter"] == chapter]
    title = book.chapters[chapter]["title"] if chapter is not None else book.name
    return {"key": book.key, "chapter": chapter, "title": title, "cards": [_card_text(c) for c in cards]}


def record_test(db: Session, user: User, key: str, chapter: int | None, total: int, right: int, seconds: float) -> None:
    """A test of a chapter's cards (None: the whole book): best and last score. It doesn't move the cards'
    schedule; the time counts as reviewing."""
    book = get(key)
    if chapter is not None and not 0 <= chapter < len(book.chapters):
        raise LookupError("No such chapter")
    if not 0 < total <= len(book.cards) + len(_own_rows(db, user, key)) or not 0 <= right <= total:
        raise ValueError("A test has 1 or more cards and can't have more right than it asked")
    row = _book_row(db, user, book)
    today = _today(db, user)
    tests = dict((row.study or {}).get("tests", {}))
    name = "all" if chapter is None else str(chapter)
    before = tests.get(name)
    score = round(100 * right / total)
    tests[name] = {"last": score, "best": max(score, before["best"]) if before else score, "total": total,
                   "right": right, "day": today.isoformat(), "times": (before or {}).get("times", 0) + 1}
    row.study = {**(row.study or {}), "tests": tests}
    day = _day_row(db, user, key, today)
    day.review_s += int(min(MAX_SECONDS, max(0, seconds)))
    _found_skill(db, user, book, today)
    db.commit()


def set_options(db: Session, user: User, key: str, per_day: int) -> None:
    if not 0 <= per_day <= MAX_NEW_PER_DAY:
        raise ValueError(f"New cards a day: 0 to {MAX_NEW_PER_DAY}")
    row = _book_row(db, user, get(key))
    row.study = {**(row.study or {}), "new_per_day": per_day}
    db.commit()


# ---- Your own cards -------------------------------------------------------------------------------

def _clean_side(text: str | None, side: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError(f"A card needs a {side}")
    if len(text) > MAX_CARD_TEXT:
        raise ValueError(f"The {side} is up to {MAX_CARD_TEXT} characters")
    return text


def _clean_chapter(book: StudyBook, chapter: int | None) -> int | None:
    if chapter is not None and not 0 <= chapter < len(book.chapters):
        raise ValueError(f"The chapter is 0 to {len(book.chapters) - 1}, or none for the whole book")
    return chapter


def _own_out(book: StudyBook, row: StudyOwnCard, state: StudyCard | None) -> dict:
    return {**_card_text(_own_card(row)), "chapter": row.chapter,
            "chapter_title": book.chapters[row.chapter]["title"] if row.chapter is not None else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "due": state.due.isoformat() if state else None, "reps": state.reps if state else 0,
            "known": bool(state and state.interval >= MATURE_DAYS)}


def _own_row(db: Session, user: User, key: str, card_id: int) -> StudyOwnCard:
    row = db.scalar(select(StudyOwnCard).where(StudyOwnCard.id == card_id, StudyOwnCard.user_id == user.id,
                                               StudyOwnCard.book_key == key))
    if row is None:
        raise LookupError("No such card")
    return row


def own_cards(db: Session, user: User, key: str, chapter: int | None = None) -> dict:
    """The cards you wrote for a book, newest first (only one chapter's when it's given)"""
    book = get(key)
    _book_row(db, user, book)
    states = _states(db, user, key)
    rows = [r for r in reversed(_own_rows(db, user, key)) if chapter is None or r.chapter == chapter]
    return {"key": book.key, "cards": [_own_out(book, r, states.get(f"{OWN}{r.id}")) for r in rows]}


def add_own(db: Session, user: User, key: str, front: str, back: str, chapter: int | None) -> dict:
    """Write a card: it's in today's reviews straight away"""
    book = get(key)
    front, back, chapter = _clean_side(front, "front"), _clean_side(back, "back"), _clean_chapter(book, chapter)
    _book_row(db, user, book)
    if len(_own_rows(db, user, key)) >= MAX_OWN_CARDS:
        raise ValueError(f"Up to {MAX_OWN_CARDS} of your own cards a book")
    row = StudyOwnCard(user_id=user.id, book_key=key, chapter=chapter, front=front, back=back)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _own_out(book, row, None)


def edit_own(db: Session, user: User, key: str, card_id: int, changes: dict) -> dict:
    """Change a card's front, back or chapter (only the ones given); where it stands in the reviews stays"""
    book = get(key)
    row = _own_row(db, user, key, card_id)
    if "front" in changes:
        row.front = _clean_side(changes["front"], "front")
    if "back" in changes:
        row.back = _clean_side(changes["back"], "back")
    if "chapter" in changes:
        row.chapter = _clean_chapter(book, changes["chapter"])
    db.commit()
    return _own_out(book, row, _states(db, user, key).get(f"{OWN}{row.id}"))


def delete_own(db: Session, user: User, key: str, card_id: int) -> None:
    """Delete a card and where it stood in the reviews"""
    get(key)
    row = _own_row(db, user, key, card_id)
    state = db.scalar(select(StudyCard).where(StudyCard.user_id == user.id, StudyCard.book_key == key,
                                              StudyCard.card_id == f"{OWN}{row.id}"))
    if state is not None:
        db.delete(state)
    db.delete(row)
    db.commit()


def due_today(db: Session, user: User) -> list[dict]:
    """For the morning tip: every study book you've started with cards to practise today (due ones,
    then new ones up to the day's allowance, and your own new ones)"""
    from app.services import books
    owned = books.owned(db, user)
    out = []
    for key, book in STUDY.items():
        if key not in owned:
            continue
        q = queue(db, user, key)
        if q["cards"]:
            out.append({"key": key, "name": book.name, "due": q["due"], "new": q["new"], "cards": len(q["cards"])})
    return out


# ---- Views ---------------------------------------------------------------------------------------

AUDIO_FILE = re.compile(r"ch\d{2}\.mp3")


def audio_file(key: str, file: str) -> Path:
    """A chapter's MP3 kept with the book, for the server to send"""
    get(key)
    path = CONTENT / key / "audio" / file
    if not AUDIO_FILE.fullmatch(file) or not path.is_file():
        raise LookupError("No such audio")
    return path


def audio_url(book: StudyBook, file: str, here: str | None) -> str | None:
    """Where the app plays a chapter from: STUDY_AUDIO_BASE, else this server (`here`, its own address)
    if the file is kept with the book, else nowhere yet"""
    base = settings.study_audio_base
    if base:
        return f"{base.rstrip('/')}/{book.key}/{file}"
    if here and (CONTENT / book.key / "audio" / file).is_file():
        return f"{here.rstrip('/')}/study/{book.key}/audio/{file}"
    return None


def overview(db: Session, user: User, key: str, here: str | None = None) -> dict:
    """The plan: every chapter and lesson with what's done, the cards (seen, known, due), today's work,
    the streak and pace, and where the audio stopped"""
    from app.services import skills
    book = get(key)
    row = _book_row(db, user, book)
    today = _today(db, user)
    done = _done(db, user, key)
    states = _states(db, user, key)
    days = _days(db, user, key)
    own = [_own_card(r) for r in _own_rows(db, user, key)]
    own_ids = {c["id"] for c in own}
    cards_of: dict[str, list[dict]] = {}
    for c in book.cards:
        cards_of.setdefault(c["lesson"], []).append(c)
    tests = (row.study or {}).get("tests", {})
    read = row.chapters_read or {}

    chapters = []
    for ch in book.chapters:
        lessons = [{"id": l["id"], "title": l["title"], "start": l["start"], "end": l["end"], "done": l["id"] in done,
                    "cards": len(cards_of.get(l["id"], []))} for l in ch["lessons"]]
        mine = [c["id"] for c in own if c["chapter"] == ch["index"]]
        ids = [c["id"] for l in ch["lessons"] for c in cards_of.get(l["id"], [])] + mine
        chapters.append({
            "index": ch["index"], "title": ch["title"], "tag": ch["tag"], "blurb": ch["blurb"],
            "audio": {"url": audio_url(book, ch["audio"]["file"], here), "file": ch["audio"]["file"], "seconds": ch["audio"]["seconds"]} if ch["audio"] else None,
            "lessons": lessons, "read": str(ch["index"]) in read, "test": tests.get(str(ch["index"])),
            "cards": {"total": len(ids), "own": len(mine), "seen": sum(1 for i in ids if i in states),
                      "known": sum(1 for i in ids if i in states and states[i].interval >= MATURE_DAYS)},
        })

    due = sum(1 for s in states.values() if s.due <= today)
    new_today = sum(1 for card_id, s in states.items() if s.first_day == today and card_id not in own_ids)
    waiting = sum(1 for c in book.cards if c["lesson"] in done and c["id"] not in states)
    own_new = sum(1 for c in own if c["id"] not in states)
    by_day = {d.day: d for d in days}
    streak, cursor = 0, today if today in by_day else today - timedelta(days=1)
    while cursor in by_day:
        streak, cursor = streak + 1, cursor - timedelta(days=1)
    fortnight = sum(1 for d in done.values() if d > today - timedelta(days=14))
    per_week = round(fortnight / 2, 1)
    left = len(book.lessons) - len(done)
    next_lesson = next(({"chapter": ch["index"], "id": l["id"], "title": l["title"], "chapter_title": ch["title"]}
                        for ch in book.chapters for l in ch["lessons"] if l["id"] not in done), None)
    skill = skills.owned(db, user).get(book.skill)
    from app.services.skill_library import CATALOGUE
    item = CATALOGUE.get(book.skill, {})
    week = [today - timedelta(days=back) for back in range(6, -1, -1)]
    return {
        "key": book.key, "name": book.name, "icon": book.icon, "blurb": book.blurb,
        "skill": {"key": book.skill, "name": skill.name if skill else item.get("name", book.skill),
                  "icon": skill.icon if skill else item.get("icon"), "found": skill is not None},
        "audio_ready": any(c["audio"] and c["audio"]["url"] for c in chapters),
        "chapters": chapters,
        "progress": {
            "lessons": len(book.lessons), "lessons_done": len(done), "chapters": len(book.chapters), "chapters_read": len(read),
            "cards": len(book.cards), "own_cards": len(own), "cards_seen": len(states), "cards_known": sum(1 for s in states.values() if s.interval >= MATURE_DAYS),
        },
        "today": {
            "day": today.isoformat(), "due": due, "new": min(waiting, max(0, new_per_day(row) - new_today)) + own_new,
            "own_new": own_new, "new_waiting": waiting + own_new,
            "new_per_day": new_per_day(row),
            "reviews": by_day[today].reviews if today in by_day else 0,
            "minutes": round(sum(getattr(by_day[today], f) for f in ("listen_s", "read_s", "review_s")) / 60) if today in by_day else 0,
        },
        "week": [{"day": d.isoformat(), "minutes": round((by_day[d].listen_s + by_day[d].read_s + by_day[d].review_s) / 60) if d in by_day else 0,
                  "reviews": by_day[d].reviews if d in by_day else 0} for d in week],
        "totals": {"listen_minutes": round(sum(d.listen_s for d in days) / 60), "read_minutes": round(sum(d.read_s for d in days) / 60),
                   "review_minutes": round(sum(d.review_s for d in days) / 60), "reviews": sum(d.reviews for d in days),
                   "correct": sum(d.correct for d in days)},
        "streak": streak,
        "pace": {"lessons_per_week": per_week,
                 "finish_on": (today + timedelta(days=round(7 * left / per_week))).isoformat() if per_week and left else None},
        "next_lesson": next_lesson,
        "position": (row.study or {}).get("position"),
        "test": tests.get("all"),
    }


def chapter(db: Session, user: User, key: str, index: int, here: str | None = None) -> dict:
    """One chapter to read: its lessons' blocks, its audio, and its cards (for the test)"""
    book = get(key)
    _book_row(db, user, book)
    ch = next((c for c in book.chapters if c["index"] == index), None)
    if ch is None:
        raise LookupError("No such chapter")
    done = _done(db, user, key)
    ids = {l["id"] for l in ch["lessons"]}
    return {
        "key": book.key, "name": book.name, "index": ch["index"], "title": ch["title"], "tag": ch["tag"], "blurb": ch["blurb"],
        "audio": {"url": audio_url(book, ch["audio"]["file"], here), "file": ch["audio"]["file"], "seconds": ch["audio"]["seconds"]} if ch["audio"] else None,
        "lessons": [{**l, "done": l["id"] in done} for l in ch["lessons"]],
        "cards": [_card_text(c) for c in book.cards if c["lesson"] in ids]
                 + [_card_text(c) for c in map(_own_card, _own_rows(db, user, key)) if c["chapter"] == index],
        "chapters": len(book.chapters),
    }
