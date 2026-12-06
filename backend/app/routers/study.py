from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.routers.books import _run
from app.services import study

router = APIRouter(prefix="/study", tags=["study"])


class LessonIn(BaseModel):
    done: bool


class ReviewIn(BaseModel):
    grade: int = Field(ge=1, le=4)  # again, hard, good, easy
    seconds: float = Field(default=0, ge=0)


class TimeIn(BaseModel):
    listen: float = Field(default=0, ge=0)
    read: float = Field(default=0, ge=0)
    position: dict[str, Any] | None = None  # {"chapter", "t"}: where the audio stopped


class TestIn(BaseModel):
    chapter: int | None = None  # None: the whole book
    total: int
    right: int
    seconds: float = Field(default=0, ge=0)


class OptionsIn(BaseModel):
    new_per_day: int


def _here(request: Request) -> str:
    """This server's own address as the phone sees it (behind Railway's proxy: https and the public host)"""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


@router.get("/{key}/audio/{file}")
def get_audio(key: str, file: str):
    """A chapter's MP3 when it's kept with the book. No sign-in: the player and the offline download fetch it
    as a plain file; seeking works through Range requests."""
    path = _run(lambda: study.audio_file(key, file))
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=604800"})


@router.get("/{key}")
def get_plan(key: str, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The learning plan: chapters and lessons done, cards seen and known, today's reviews, streak, pace"""
    return _run(lambda: study.overview(db, current_user, key, _here(request)))


@router.get("/{key}/chapters/{index}")
def get_chapter(key: str, index: int, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A chapter's lessons to read and listen to, and its cards"""
    return _run(lambda: study.chapter(db, current_user, key, index, _here(request)))


@router.post("/{key}/lessons/{lesson_id}")
def set_lesson(key: str, lesson_id: str, payload: LessonIn, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Finish a lesson (its cards join the reviews) or take it back"""
    _run(lambda: study.set_lesson(db, current_user, key, lesson_id, payload.done))
    return study.overview(db, current_user, key, _here(request))


@router.get("/{key}/queue")
def get_queue(key: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Today's cards: the due ones, then new ones up to the day's allowance"""
    return _run(lambda: study.queue(db, current_user, key))


@router.post("/{key}/cards/{card_id}/review")
def review_card(key: str, card_id: str, payload: ReviewIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _run(lambda: study.review(db, current_user, key, card_id, payload.grade, payload.seconds))


@router.post("/{key}/time")
def add_time(key: str, payload: TimeIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Seconds listened and read since the last report (they grow the book's skill), and the audio position"""
    _run(lambda: study.add_time(db, current_user, key, payload.listen, payload.read, payload.position))
    return {"ok": True}


@router.get("/{key}/tests")
def get_test(key: str, chapter: int | None = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The cards for a test: a chapter's, or (no chapter) every finished lesson's"""
    return _run(lambda: study.test_cards(db, current_user, key, chapter))


@router.post("/{key}/tests")
def record_test(key: str, payload: TestIn, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _run(lambda: study.record_test(db, current_user, key, payload.chapter, payload.total, payload.right, payload.seconds))
    return study.overview(db, current_user, key, _here(request))


@router.patch("/{key}")
def set_options(key: str, payload: OptionsIn, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """How many new cards a day"""
    _run(lambda: study.set_options(db, current_user, key, payload.new_per_day))
    return study.overview(db, current_user, key, _here(request))
