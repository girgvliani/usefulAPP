"""Wellbeing: the WHO-5 Well-Being Index, five questions about the last two weeks (WHO Collaborating
Centre in Mental Health, 1998; validated widely: Topp et al., 2015). Answers 0-5 each; the raw sum
×4 gives 0-100. 50 or lower means low wellbeing; 28 or lower is a reason to talk to a doctor.

Taken about once a week; with the daily mood, energy and stress ratings from the check-in it makes the
Wellbeing stat (character_stats.wellbeing). It's private: friends and leaderboards never see it.
"""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, WellbeingCheck
from app.services import profiles

QUESTIONS = [
    "I have felt cheerful and in good spirits",
    "I have felt calm and relaxed",
    "I have felt active and vigorous",
    "I woke up feeling fresh and rested",
    "My daily life has been filled with things that interest me",
]
ANSWERS = [  # value, label
    (5, "All of the time"), (4, "Most of the time"), (3, "More than half of the time"),
    (2, "Less than half of the time"), (1, "Some of the time"), (0, "At no time"),
]
EVERY_DAYS = 7  # due again after a week
LOW = 50
VERY_LOW = 28


def score(answers: list[int]) -> int:
    return 4 * sum(answers)


def band(value: int) -> str:
    if value <= VERY_LOW:
        return "very_low"
    if value <= LOW:
        return "low"
    return "good" if value < 76 else "great"


def history(db: Session, user: User, since: date | None = None) -> list[WellbeingCheck]:
    query = select(WellbeingCheck).where(WellbeingCheck.user_id == user.id)
    if since:
        query = query.where(WellbeingCheck.day >= since)
    return list(db.scalars(query.order_by(WellbeingCheck.day.desc())))


def save(db: Session, user: User, answers: list[int]) -> WellbeingCheck:
    """Today's check (taken again today, it replaces the earlier one)"""
    today = profiles.today(db, user)
    row = db.scalar(select(WellbeingCheck).where(WellbeingCheck.user_id == user.id, WellbeingCheck.day == today))
    if row is None:
        row = WellbeingCheck(user_id=user.id, day=today)
        db.add(row)
    row.answers = list(answers)
    row.score = score(answers)
    db.commit()
    return row


def view(db: Session, user: User) -> dict:
    today = profiles.today(db, user)
    checks = history(db, user)
    last = checks[0] if checks else None
    due_on = last.day + timedelta(days=EVERY_DAYS) if last else today
    return {
        "questions": QUESTIONS,
        "answers": [{"value": v, "label": label} for v, label in ANSWERS],
        "last": {"day": last.day.isoformat(), "score": last.score, "band": band(last.score), "answers": last.answers} if last else None,
        "due": due_on <= today, "due_on": due_on.isoformat(),
        "history": [{"day": c.day.isoformat(), "score": c.score, "band": band(c.score)} for c in checks[:26]],
    }


def for_stats(db: Session, user: User, since: date) -> list[dict]:
    """Checks for the Wellbeing stat: [{date, score}], newest last"""
    return [{"date": c.day.isoformat(), "score": c.score} for c in reversed(history(db, user, since))]
