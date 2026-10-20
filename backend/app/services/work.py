"""The work timer: sessions of deep or shallow work, run like a fast (one at a time, started now or
earlier, stopped when you're done), or logged afterwards.

A session belongs to the day it started (in your timezone). Each day's sessions fill that day's
phone-side values, so the check-in and the stats see them without typing:
- work.total: every session's hours; work.deep: the deep ones (Mental Power, Scientist's Deep work, XP)
- the Businessman path's "Revenue work": the hours spent on a paid project
A check-in value typed by hand still wins over these, as with any phone value.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailyLog, Project, SubClass, User, WorkSession
from app.services import daily_logs, profiles

KINDS = ("deep", "shallow")
MAX_HOURS = 16  # one session
BACK_DAYS = 14  # how far back a session may start


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def zone_of(db: Session, user: User) -> ZoneInfo:
    return ZoneInfo(profiles.get_profile(db, user).timezone)


def minutes(session: WorkSession, at: datetime | None = None) -> float:
    end = session.ended_at or at or now()
    return max(0.0, (aware(end) - aware(session.started_at)).total_seconds() / 60)


def day_of(session: WorkSession, zone: ZoneInfo) -> date:
    return aware(session.started_at).astimezone(zone).date()


def active(db: Session, user: User) -> WorkSession | None:
    return db.scalar(select(WorkSession).where(WorkSession.user_id == user.id, WorkSession.ended_at.is_(None)))


def sessions_since(db: Session, user: User, since: datetime) -> list[WorkSession]:
    return list(db.scalars(select(WorkSession).where(WorkSession.user_id == user.id, WorkSession.started_at >= since)
                           .order_by(WorkSession.started_at.desc())))


def own_project(db: Session, user: User, project_id: int | None) -> Project | None:
    if project_id is None:
        return None
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise LookupError("No such project")
    return project


def check_times(started: datetime, ended: datetime | None) -> None:
    latest = now() + timedelta(minutes=5)  # a little clock drift is fine
    if aware(started) > latest:
        raise ValueError("A session can't start in the future")
    if aware(started) < now() - timedelta(days=BACK_DAYS):
        raise ValueError(f"That start is more than {BACK_DAYS} days ago")
    if ended is not None:
        if aware(ended) > latest:
            raise ValueError("A session can't end in the future")
        if aware(ended) <= aware(started):
            raise ValueError("The end has to be after the start")
        if aware(ended) - aware(started) > timedelta(hours=MAX_HOURS):
            raise ValueError(f"A session is at most {MAX_HOURS} hours")


def _revenue_sub(db: Session, user: User) -> SubClass | None:
    """The Businessman path's Revenue work, if it's switched on"""
    return db.scalar(select(SubClass).where(SubClass.user_id == user.id, SubClass.path_key == "businessman",
                                            SubClass.template_key == "revenue_work", SubClass.active.is_(True)))


def sync_day(db: Session, user: User, day: date) -> None:
    """Writes the day's finished sessions into its log (phone side): hours worked, deep hours, and
    hours on paid projects for Revenue work. A day with no sessions loses those values again."""
    zone = zone_of(db, user)
    start = datetime.combine(day, datetime.min.time(), zone)
    done = [s for s in db.scalars(select(WorkSession).where(
        WorkSession.user_id == user.id, WorkSession.ended_at.is_not(None),
        WorkSession.started_at >= start - timedelta(hours=1), WorkSession.started_at < start + timedelta(days=1, hours=1)))
        if day_of(s, zone) == day]
    hours = lambda items: round(sum(minutes(s) for s in items) / 60, 2)
    log = daily_logs.get_log(db, user, day)
    if log is None and not done:
        return
    if log is None:
        log = DailyLog(user_id=user.id, date=day, auto={}, manual={}, journal={})
        db.add(log)
    auto = {section: dict(fields) for section, fields in (log.auto or {}).items()}
    work = auto.pop("work", {})
    work.pop("total", None)
    work.pop("deep", None)
    if done:
        work["total"] = hours(done)
        work["deep"] = hours([s for s in done if s.kind == "deep"])
    if work:
        auto["work"] = work
    revenue = _revenue_sub(db, user)
    if revenue is not None:
        custom = auto.pop("custom", {})
        paid = hours([s for s in done if s.project_id is not None])
        if paid > 0:
            custom[str(revenue.id)] = paid
        else:
            custom.pop(str(revenue.id), None)
        if custom:
            auto["custom"] = custom
    log.auto = auto  # a new dict, so the JSON column is saved
    if daily_logs.is_empty(log):
        db.delete(log)
    db.commit()


def view(db: Session, session: WorkSession, zone: ZoneInfo) -> dict:
    project = db.get(Project, session.project_id) if session.project_id else None
    return {
        "id": session.id, "kind": session.kind, "note": session.note, "source": session.source or "timer", "quality": session.quality,
        "project": {"id": project.id, "name": project.name} if project else None,
        "started_at": aware(session.started_at).isoformat(),
        "ended_at": aware(session.ended_at).isoformat() if session.ended_at else None,
        "minutes": round(minutes(session)), "active": session.ended_at is None,
        "day": day_of(session, zone).isoformat(),
    }


def overview(db: Session, user: User) -> dict:
    """The session running now, today's sessions and totals, the last 7 days, and your open projects"""
    zone = zone_of(db, user)
    today = profiles.today(db, user)
    since = datetime.combine(today - timedelta(days=13), datetime.min.time(), zone)
    recent = sessions_since(db, user, since)
    by_day: dict[str, dict] = {}
    for s in recent:
        if s.ended_at is None:  # the running one: the apps add it live
            continue
        d = day_of(s, zone).isoformat()
        entry = by_day.setdefault(d, {"total": 0.0, "deep": 0.0})
        entry["total"] += minutes(s)
        if s.kind == "deep":
            entry["deep"] += minutes(s)
    week = []
    for back in range(6, -1, -1):
        d = (today - timedelta(days=back)).isoformat()
        entry = by_day.get(d, {"total": 0.0, "deep": 0.0})
        week.append({"day": d, "minutes": round(entry["total"]), "deep_minutes": round(entry["deep"])})
    week_total = sum(w["minutes"] for w in week)
    week_deep = sum(w["deep_minutes"] for w in week)
    running = active(db, user)
    projects = db.scalars(select(Project).where(Project.user_id == user.id, Project.completed.is_(False)).order_by(Project.deadline))
    return {
        "active": view(db, running, zone) if running else None,
        "today": [view(db, s, zone) for s in recent if day_of(s, zone) == today],
        "today_minutes": week[-1]["minutes"], "today_deep_minutes": week[-1]["deep_minutes"],
        "week": week, "week_minutes": week_total, "week_deep_minutes": week_deep,
        "deep_share": round(week_deep / week_total, 2) if week_total else None,
        "history": [view(db, s, zone) for s in recent if s.ended_at is not None][:40],
        "projects": [{"id": p.id, "name": p.name} for p in projects],
    }
