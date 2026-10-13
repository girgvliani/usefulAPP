"""
Business logic ported from the original life_rpg.py PersonalLifeRPG class.
Formulas and constants are kept identical to the original CLI so XP/level
math behaves exactly the same as before - operating on Postgres rows
(scoped per-user) instead of an in-memory dict loaded from JSON.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services import profiles

from app.models import (
    EpicMilestone,
    Income,
    LifeArea,
    Project,
    Todo,
    User,
)

DAILY_DECAY = 5

# General areas for a new account; everyone renames or adds their own
DEFAULT_LIFE_AREAS = [
    "Health - Exercise",
    "Health - Sleep",
    "Health - Hygiene",
    "Learning - Study",
    "Learning - Reading",
    "Career - Work Skills",
    "Career - Side Projects",
    "Mind - Focus",
    "Social Balance",
]

# The built-in areas (sleep XP still lands in Health - Sleep by name) can't be renamed or deleted
PROTECTED_AREAS = {"Health - Exercise", "Health - Sleep", "Health - Hygiene", "Social Balance"}


def seed_new_user(db: Session, user: User) -> None:
    """Neutral starting rows for a new account: general life areas, no milestones, no income goal.
    Everyone adds their own milestones and goals."""
    for name in DEFAULT_LIFE_AREAS:
        db.add(LifeArea(user_id=user.id, name=name, level=1, xp=0))
    db.add(Income(user_id=user.id, monthly_goal=0, current_month_earnings=0, target_month=""))
    db.commit()
    profiles.get_profile(db, user)


def calculate_level(xp: int) -> int:
    return (xp // 150) + 1


def calculate_time_multiplier(deadline: date, completed: date) -> float:
    days_diff = (completed - deadline).days
    if days_diff <= 0:
        return 1.5
    elif days_diff <= 7:
        return 1.0
    return 0.5


def _life_areas(db: Session, user: User) -> list[LifeArea]:
    return list(db.scalars(select(LifeArea).where(LifeArea.user_id == user.id)))


def get_life_area(db: Session, user: User, area_id: int) -> LifeArea | None:
    return db.scalar(select(LifeArea).where(LifeArea.user_id == user.id, LifeArea.id == area_id))


def add_xp(db: Session, user: User, area: LifeArea, points: int) -> dict:
    """Add XP to a life area, recalculating its level"""
    old_level = area.level
    area.xp += points
    area.last_active = date.today()
    area.level = calculate_level(area.xp)
    db.commit()
    db.refresh(area)
    return {"area": area, "leveled_up": area.level > old_level, "achievement": None}


def apply_daily_decay(db: Session, user: User) -> None:
    """Runs once per calendar day per user, mirroring the original 'decay on load' behavior."""
    today = date.today()
    if user.last_login == today:
        return

    days_passed = (today - user.last_login).days
    if days_passed > 0:
        for area in _life_areas(db, user):
            decay_amount = DAILY_DECAY * days_passed
            area.xp = max(0, area.xp - decay_amount)
            area.level = calculate_level(area.xp)
    user.last_login = today
    db.commit()


def log_sleep(db: Session, user: User, hours: float) -> dict:
    if 7 <= hours <= 8:
        xp = 20
    elif hours >= 6:
        xp = 10
    else:
        xp = 5
    area = db.scalar(select(LifeArea).where(LifeArea.user_id == user.id, LifeArea.name == "Health - Sleep"))
    return add_xp(db, user, area, xp)


def add_project(db: Session, user: User, name: str, value: int, deadline: date) -> Project:
    project = Project(user_id=user.id, name=name, value=value, deadline=deadline, completed=False)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def complete_project(db: Session, user: User, project_id: int) -> Project | None:
    project = db.scalar(
        select(Project).where(Project.user_id == user.id, Project.id == project_id, Project.completed == False)  # noqa: E712
    )
    if not project:
        return None

    today = date.today()
    project.completed = True
    project.completion_date = today

    income = db.scalar(select(Income).where(Income.user_id == user.id))
    income.current_month_earnings += project.value

    multiplier = calculate_time_multiplier(project.deadline, today)
    base_xp = project.value // 10
    xp = int(base_xp * multiplier)

    work_areas = [a for a in _life_areas(db, user) if "Work Skills" in a.name]  # "Work Skills - X" or "Career - Work Skills"
    if work_areas:
        xp_per_area = xp // len(work_areas)
        for area in work_areas:
            add_xp(db, user, area, xp_per_area)

    db.commit()
    db.refresh(project)
    return project


def add_todo(db: Session, user: User, task: str, area_id: int, base_xp: int, deadline: date) -> Todo | None:
    area = get_life_area(db, user, area_id)
    if not area:
        return None
    todo = Todo(user_id=user.id, task=task, area_id=area_id, base_xp=base_xp, deadline=deadline, completed=False)
    db.add(todo)
    db.commit()
    db.refresh(todo)
    return todo


def complete_todo(db: Session, user: User, todo_id: int) -> Todo | None:
    todo = db.scalar(
        select(Todo).where(Todo.user_id == user.id, Todo.id == todo_id, Todo.completed == False)  # noqa: E712
    )
    if not todo:
        return None

    today = date.today()
    todo.completed = True
    todo.completion_date = today

    multiplier = calculate_time_multiplier(todo.deadline, today)
    xp = int(todo.base_xp * multiplier)

    area = get_life_area(db, user, todo.area_id)
    add_xp(db, user, area, xp)

    db.commit()
    db.refresh(todo)
    return todo


def complete_epic_milestone(db: Session, user: User, key: str) -> EpicMilestone | None:
    milestone = db.scalar(select(EpicMilestone).where(EpicMilestone.user_id == user.id, EpicMilestone.key == key))
    if not milestone or milestone.completed:
        return None

    milestone.completed = True
    areas = _life_areas(db, user)
    if areas:
        xp_per_area = milestone.xp_reward // len(areas)
        for area in areas:
            add_xp(db, user, area, xp_per_area)

    db.commit()
    db.refresh(milestone)
    return milestone


def manual_xp_adjustment(db: Session, user: User, area_id: int, xp: int) -> LifeArea | None:
    area = get_life_area(db, user, area_id)
    if not area:
        return None
    add_xp(db, user, area, xp)
    return area
