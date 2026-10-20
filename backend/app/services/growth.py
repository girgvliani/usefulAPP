"""Growth timeline (Phase 11.5): you a month, three months and a year ago against now, and the year (or
the time since you started) in one card.

XP then = XP now minus everything dated after that day (daily activity, paths, books, achievements).
Quests and goals carry no date, so they count as if they were always there.
"""
from datetime import date, timedelta
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailyLog, User, UserPath
from app.services import achievements, books, character_stats, daily_logs, levels, profiles

POINTS = ((30, "A month ago"), (90, "Three months ago"), (365, "A year ago"))


def _first_day(db: Session, user: User) -> date:
    """When this person started: their first logged day, or the day they signed up"""
    first = db.scalar(select(DailyLog.date).where(DailyLog.user_id == user.id).order_by(DailyLog.date).limit(1))
    joined = user.created_at.date() if user.created_at else None
    return min(d for d in (first, joined) if d is not None) if (first or joined) else profiles.today(db, user)


def timeline(db: Session, user: User, sheet_for: Callable[[date], dict]) -> dict:
    today = profiles.today(db, user)
    summary = levels.summary(db, user)
    per_day: dict[str, int] = summary["per_day"]
    earned = achievements.earned_rows(db, user)  # {key: when}
    reads = [date.fromisoformat(d) for row in books.owned(db, user).values() for d in (row.chapters_read or {}).values()]
    first = _first_day(db, user)
    names = {key: name for key, name, _ in character_stats.CATEGORIES}

    def snapshot(day: date, label: str, back: int) -> dict:
        later = sum(xp for d, xp in per_day.items() if d > day.isoformat())
        later += sum(achievements.BY_KEY[k].xp for k, when in earned.items() if when.date() > day)
        xp = max(0, summary["xp"] - later)
        level = levels.level_for(xp)
        sheet = sheet_for(day)
        return {
            "back": back, "label": label, "date": day.isoformat(), "before_start": day < first,
            "xp": xp, "level": level, "title": levels.title_for(level), "overall": sheet["overall"],
            "categories": [{"key": k, "name": names[k], "score": sheet["categories"].get(k)} for k in names],
            "achievements": sum(1 for when in earned.values() if when.date() <= day),
            "chapters_read": sum(1 for d in reads if d <= day),
        }

    now = snapshot(today, "Now", 0)
    then = [snapshot(today - timedelta(days=back), label, back) for back, label in POINTS]

    # The year in one card: from a year ago, or from the day you started if that's later
    since = max(today - timedelta(days=365), first)
    start = snapshot(since, "Start", (today - since).days) if since > today - timedelta(days=365) else then[-1]
    gains = [(c["name"], c["score"] - s["score"]) for c, s in zip(now["categories"], start["categories"])
             if c["score"] is not None and s["score"] is not None]
    best_day = max(((d, xp) for d, xp in per_day.items() if d >= since.isoformat()), key=lambda x: x[1], default=None)
    finished = 0
    for key, row in books.owned(db, user).items():
        read = row.chapters_read or {}
        book = books.BOOKS.get(key)
        if book and len(read) >= len(book.chapters) and max(read.values()) >= since.isoformat():
            finished += 1
    checkins = sum(1 for log in db.scalars(select(DailyLog).where(DailyLog.user_id == user.id, DailyLog.date >= since)) if daily_logs.checked_in(log))
    paths_started = [p.path_key for p in db.scalars(select(UserPath).where(UserPath.user_id == user.id, UserPath.started_on >= since))]
    year = {
        "since": since.isoformat(), "days": (today - since).days, "whole_year": since == today - timedelta(days=365),
        "xp": now["xp"] - start["xp"], "levels": now["level"] - start["level"],
        "achievements": sum(1 for when in earned.values() if when.date() >= since),
        "chapters_read": sum(1 for d in reads if d >= since), "books_finished": finished, "checkins": checkins,
        "best_day": {"date": best_day[0], "xp": best_day[1]} if best_day and best_day[1] > 0 else None,
        "biggest_gain": ({"name": max(gains, key=lambda g: g[1])[0], "points": max(gains, key=lambda g: g[1])[1]}
                         if gains and max(g[1] for g in gains) > 0 else None),
        "paths_started": paths_started,
    }
    return {"first_day": first.isoformat(), "now": now, "then": then, "year": year}
