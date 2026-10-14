from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User, WorkSession
from app.services import profiles, work

router = APIRouter(prefix="/work", tags=["work"])

Kind = Literal["deep", "shallow"]
Source = Literal["timer", "book"]  # the work timer, or the Deep Work book (both are the same deep work)
Quality = Field(default=None, ge=1, le=5)


class StartIn(BaseModel):
    kind: Kind = "deep"
    source: Source = "timer"
    project_id: int | None = None
    note: str | None = Field(default=None, max_length=200)
    started_at: datetime | None = None  # earlier than now when you started before opening the app


class StopIn(BaseModel):
    ended_at: datetime | None = None  # defaults to now
    quality: int | None = Quality


class LogIn(BaseModel):
    """A session afterwards: how long, which day (default today)"""
    kind: Kind = "deep"
    source: Source = "timer"
    quality: int | None = Quality
    minutes: int = Field(ge=1, le=work.MAX_HOURS * 60)
    day: date | None = None
    project_id: int | None = None
    note: str | None = Field(default=None, max_length=200)


class SessionUpdate(BaseModel):
    kind: Kind | None = None
    quality: int | None = Quality
    project_id: int | None = None
    clear_project: bool = False
    note: str | None = Field(default=None, max_length=200)
    started_at: datetime | None = None
    ended_at: datetime | None = None


def _run(fn):
    try:
        return fn()
    except LookupError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))


def _get(db: Session, user: User, session_id: int) -> WorkSession:
    session = db.scalar(select(WorkSession).where(WorkSession.id == session_id, WorkSession.user_id == user.id))
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such session")
    return session


@router.get("")
def overview(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The session running now (if any), today's sessions and totals, the last 7 days, deep share,
    recent sessions and your open projects"""
    return work.overview(db, current_user)


@router.post("", status_code=status.HTTP_201_CREATED)
def start(payload: StartIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Start the timer (now, or at an earlier time). One session runs at a time."""
    if work.active(db, current_user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A session is already running: stop it first")
    started = payload.started_at or work.now()

    def go():
        work.own_project(db, current_user, payload.project_id)
        work.check_times(started, None)
        db.add(WorkSession(user_id=current_user.id, kind=payload.kind, source=payload.source, project_id=payload.project_id,
                           note=payload.note, started_at=started))
        db.commit()
    _run(go)
    return work.overview(db, current_user)


@router.post("/log", status_code=status.HTTP_201_CREATED)
def log(payload: LogIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Log a session you didn't time: today it ends now; an earlier day, it's put from 09:00"""
    zone = work.zone_of(db, current_user)
    today = profiles.today(db, current_user)
    day = payload.day or today
    if day > today:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That day hasn't happened yet")
    if day == today:
        ended = work.now()
        started = ended - timedelta(minutes=payload.minutes)
        if work.day_of(WorkSession(started_at=started), zone) != today:  # longer than today so far
            started = datetime.combine(today, datetime.min.time(), zone)
            ended = started + timedelta(minutes=payload.minutes)
    else:
        started = datetime.combine(day, datetime.min.time(), zone) + timedelta(hours=9)
        ended = started + timedelta(minutes=payload.minutes)

    def go():
        work.own_project(db, current_user, payload.project_id)
        work.check_times(started, min(ended, work.now()))
        db.add(WorkSession(user_id=current_user.id, kind=payload.kind, source=payload.source, quality=payload.quality,
                           project_id=payload.project_id, note=payload.note, started_at=started,
                           ended_at=min(ended, work.now()) if day == today else ended))
        db.commit()
    _run(go)
    work.sync_day(db, current_user, day)
    return work.overview(db, current_user)


@router.post("/{session_id}/stop")
def stop(session_id: int, payload: StopIn | None = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stop the timer now (or at the time given); the day's hours fill in"""
    session = _get(db, current_user, session_id)
    if session.ended_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That session has already stopped")
    ended = (payload.ended_at if payload else None) or work.now()
    _run(lambda: work.check_times(session.started_at, ended))
    session.ended_at = ended
    if payload and payload.quality is not None:
        session.quality = payload.quality
    db.commit()
    work.sync_day(db, current_user, work.day_of(session, work.zone_of(db, current_user)))
    return work.overview(db, current_user)


@router.patch("/{session_id}")
def update(session_id: int, payload: SessionUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Change a session: deep or shallow, its project, note, start or end"""
    session = _get(db, current_user, session_id)
    zone = work.zone_of(db, current_user)
    before = work.day_of(session, zone)

    def go():
        if payload.project_id is not None:
            work.own_project(db, current_user, payload.project_id)
        started = payload.started_at or session.started_at
        ended = payload.ended_at or session.ended_at
        work.check_times(started, ended)
        if payload.kind:
            session.kind = payload.kind
        if payload.quality is not None:
            session.quality = payload.quality
        if payload.project_id is not None:
            session.project_id = payload.project_id
        if payload.clear_project:
            session.project_id = None
        if payload.note is not None:
            session.note = payload.note.strip() or None
        session.started_at, session.ended_at = started, ended
        db.commit()
    _run(go)
    for day in {before, work.day_of(session, zone)}:
        work.sync_day(db, current_user, day)
    return work.overview(db, current_user)


@router.delete("/{session_id}")
def remove(session_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete a session (a mistake, or one you didn't mean to start); the day's hours follow"""
    session = _get(db, current_user, session_id)
    day = work.day_of(session, work.zone_of(db, current_user))
    db.delete(session)
    db.commit()
    work.sync_day(db, current_user, day)
    return work.overview(db, current_user)
