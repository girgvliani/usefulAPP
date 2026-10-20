from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import JournalEntry, User
from app.rate_limit import limiter
from app.services import daily_logs, journal, profiles, skills

router = APIRouter(prefix="/journal", tags=["journal"])
skills_router = APIRouter(prefix="/skills", tags=["skills"])

PAST_DAYS = 60  # how far back an entry can be about


class ReadIn(BaseModel):
    text: str = Field(min_length=1, max_length=journal.MAX_TEXT)
    day: date | None = None  # default today


class SaveIn(ReadIn):
    items: list[dict[str, Any]] = Field(default=[], max_length=journal.MAX_ITEMS)  # as /journal/read gave them, maybe edited


def _day(db: Session, user: User, day: date | None) -> date:
    today = profiles.today(db, user)
    day = day or today
    if day > today or day < today - timedelta(days=PAST_DAYS):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"An entry can be about today or the last {PAST_DAYS} days")
    return day


@router.get("")
def entries(limit: int = 20, before: date | None = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Your entries, newest day first; `before` pages back"""
    return journal.recent(db, current_user, max(1, min(limit, 100)), before)


@router.post("/read")
@limiter.limit("40/hour")
def read(request: Request, payload: ReadIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """What the entry would log (Gemini reads it); nothing is saved. Each item: type field / sub / skill,
    target, value, label, icon, unit, evidence (the words it came from) and, for skills, unlocks."""
    day = _day(db, current_user, payload.day)
    try:
        items = journal.read(db, current_user, day, payload.text)
    except journal.ReadError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE if e.busy else status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(e))
    return {"day": day.isoformat(), "items": items}


@router.post("", status_code=status.HTTP_201_CREATED)
def save(payload: SaveIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Save the entry with the items you kept: their values go on the day, new skills unlock"""
    day = _day(db, current_user, payload.day)
    try:
        entry, unlocked = journal.save(db, current_user, day, payload.text, payload.items)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return {"entry": journal.view(entry), "unlocked": unlocked}


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(entry_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete an entry and take its values off the day"""
    entry = db.scalar(select(JournalEntry).where(JournalEntry.id == entry_id, JournalEntry.user_id == current_user.id))
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
    journal.delete(db, current_user, entry)


@skills_router.get("")
def discover(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The Discover tree: per area the skills you found (level, XP, practice) and hints for the hidden ones"""
    today = profiles.today(db, current_user)
    rows = daily_logs.list_logs(db, current_user, date(2000, 1, 1), today)
    return skills.view(db, current_user, {row.date.isoformat(): daily_logs.merged(row) for row in rows})


@skills_router.get("/tree")
def tree(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """What your skill tree is made of: trunk rings (great Discipline weeks), a limb per area with a branch
    per skill (level, strong weeks), and leaves from what you've learned"""
    return skills.tree(db, current_user, profiles.today(db, current_user))
