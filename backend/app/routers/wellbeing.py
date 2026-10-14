from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.services import wellbeing

router = APIRouter(prefix="/wellbeing", tags=["wellbeing"])


class CheckIn(BaseModel):
    """The five WHO-5 answers, in order: 0 (at no time) to 5 (all of the time)"""
    answers: list[Annotated[int, Field(ge=0, le=5)]] = Field(min_length=5, max_length=5)


@router.get("")
def overview(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The questions and answers, your last check (score and band), whether one is due, and past scores"""
    return wellbeing.view(db, current_user)


@router.post("")
def check(payload: CheckIn, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Save today's check (it replaces one taken earlier today)"""
    wellbeing.save(db, current_user, payload.answers)
    return wellbeing.view(db, current_user)
