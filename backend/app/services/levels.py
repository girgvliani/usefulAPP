"""Global level: every XP source in one number. Worked out from history each time, so nothing is ever
counted twice and past days count too.

XP = quest XP (life areas: todos, projects, milestones, habits) + daily activity XP (below)
     + GOAL_XP per goal reached + each earned achievement's bonus XP + paths, books and hidden skills.
Levels get steadily longer: reaching level L takes 50·L·(L+1) XP (L1 100, L2 300, L5 1,500, L10 5,500).
"""

from datetime import date, timedelta
from math import floor, sqrt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Goal, LifeArea, User
from app.services import bedtime, daily_logs, fasting, goals, profiles
from app.services.character_stats import calorie_ok

GOAL_XP = 250
LEVEL_STEP = 50
HISTORY_DAYS = 30
# (from level, title): a new title every few levels
TITLES = [(0, "Novice"), (5, "Apprentice"), (10, "Adept"), (15, "Veteran"), (20, "Elite"), (30, "Master"),
          (40, "Grandmaster"), (50, "Legend"), (1000, "Genius")]


def title_for(level: int) -> str:
    return [name for start, name in TITLES if level >= start][-1]


def xp_for_level(level: int) -> int:
    return LEVEL_STEP * level * (level + 1)


def level_for(xp: float) -> int:
    return floor((sqrt(1 + 4 * xp / LEVEL_STEP) - 1) / 2)


def day_xp(entry: dict, meals: dict | None, targets: dict, fasts: list[dict] = ()) -> list[tuple[str, int]]:
    """(reason, XP) for one day's logs, meals and fasts."""
    def get(section, key):
        return entry.get(section, {}).get(key)

    earned = []
    if entry.get('_checked_in'):
        earned.append(("Check-in", 20))
    hours = get('sleep', 'hours')
    if hours is not None and 7 <= hours <= 9:
        earned.append(("Slept 7-9h", 15))
    if (get('body', 'pushups') or 0) >= targets['pushups']:
        earned.append(("Push-up target", 15))
    if (get('body', 'steps') or 0) >= targets['steps']:
        earned.append(("Step target", 15))
    if bedtime.kept(entry, targets.get('bedtime')):
        earned.append(("In bed on time", 10))
    if deep := get('work', 'deep'):
        earned.append(("Deep work", min(40, round(10 * deep))))
    if learning := get('mind', 'learning_min'):
        earned.append(("Learning", min(30, learning // 3)))
    if (get('mind', 'meditation_min') or 0) >= 10:
        earned.append(("Meditation", 5))
    if get('body', 'shower'):
        earned.append(("Shower", 5))
    reels = get('screen', 'short_video_min')
    if reels is not None and reels <= 30:
        earned.append(("Reels under 30 min", 10))
    if contacts := get('social', 'interactions'):
        earned.append(("Social contact", min(20, 10 * contacts)))
    if meals:
        earned.append(("Meals logged", 5 * min(3, meals['count'])))
        if meals['count'] >= 3 and calorie_ok(meals['kcal'], targets['calories']):
            earned.append(("Within calories", 15))
    for f in fasts:
        earned.append((f"Fasted {f['hours']:.0f}h", fasting.fast_xp(f['hours'], f['completed'])))
    return [(reason, xp) for reason, xp in earned if xp > 0]


def gained(db: Session, user: User, summary: dict, days: int, skip: int = 0) -> dict:
    """XP gained and badges earned in the `days` days ending `skip` days before today: daily activity,
    paths and books, plus the bonus of every achievement earned in that window (quests and goals carry
    no date, so they never count here)"""
    from app.services import achievements
    today = profiles.today(db, user)
    end = today - timedelta(days=skip)
    start = end - timedelta(days=days - 1)
    xp = sum(v for d, v in summary['per_day'].items() if start.isoformat() <= d <= end.isoformat())
    earned = [k for k, when in achievements.earned_rows(db, user).items() if start <= when.date() <= end]
    return {'xp': xp + sum(achievements.BY_KEY[k].xp for k in earned), 'badges': len(earned)}


def pace(db: Session, user: User, summary: dict) -> int | None:
    """This week against your own usual: XP gained in the last 7 days as a % above (or below) your
    weekly average over the 4 weeks before. None until there's a usual to compare with."""
    week = gained(db, user, summary, 7)['xp']
    usual = gained(db, user, summary, 28, skip=7)['xp'] / 4
    return round(100 * (week - usual) / usual) if usual >= 20 else None


def summary(db: Session, user: User) -> dict:
    today = profiles.today(db, user)
    profile = profiles.get_profile(db, user)
    rows = daily_logs.list_logs(db, user, date(2000, 1, 1), today)
    meals = daily_logs.meal_totals(db, user, date(2000, 1, 1), today)
    targets = {
        'pushups': profile.pushup_target,
        'steps': profile.steps_target,
        'calories': daily_logs.nutrition_targets(db, user, today)['calories'],
        'bedtime': profiles.bedtime(profile),
    }

    days = {row.date.isoformat(): {**daily_logs.merged(row), '_checked_in': daily_logs.checked_in(row)} for row in rows}
    activity = 0
    per_day: dict[str, int] = {}
    today_items: list[tuple[str, int]] = []
    fasts: dict[str, list] = {}
    for f in fasting.summaries(db, user, date(2000, 1, 1)):
        fasts.setdefault(f['day'], []).append(f)
    for day in sorted(set(days) | set(meals) | set(fasts)):
        items = day_xp(days.get(day, {}), meals.get(day), targets, fasts.get(day, []))
        per_day[day] = sum(xp for _, xp in items)
        activity += per_day[day]
        if day == today.isoformat():
            today_items = items
    # Paths: daily and weekly targets hit on each path, and its story chapters (services/paths.py)
    from app.services import paths
    path_info = paths.summary(db, user, days)
    for day, items in path_info['by_day'].items():
        per_day[day] = per_day.get(day, 0) + sum(xp for _, xp in items)
        if day == today.isoformat():
            today_items = today_items + items
    path_xp = sum(xp for items in path_info['by_day'].values() for _, xp in items) + path_info['chapter_xp']
    # Books: chapters read, finished books, days a tracker was used (services/books.py)
    from app.services import books
    book_info = books.summary(db, user)
    for day, items in book_info['by_day'].items():
        per_day[day] = per_day.get(day, 0) + sum(xp for _, xp in items)
        if day == today.isoformat():
            today_items = today_items + items
    book_xp = sum(xp for items in book_info['by_day'].values() for _, xp in items)
    # Hidden skills: days practised and the day each was found (services/skills.py)
    from app.services import skills
    skill_info = skills.summary(db, user, days)
    for day, items in skill_info['by_day'].items():
        per_day[day] = per_day.get(day, 0) + sum(xp for _, xp in items)
        if day == today.isoformat():
            today_items = today_items + items
    history = [
        {'date': d, 'xp': per_day.get(d, 0)}
        for d in ((today - timedelta(days=back)).isoformat() for back in range(HISTORY_DAYS - 1, -1, -1))
    ]

    quests = db.scalar(select(func.coalesce(func.sum(LifeArea.xp), 0)).where(LifeArea.user_id == user.id)) or 0
    data = daily_logs.stats_input(db, user, today)
    reached = sum(
        1 for goal in db.scalars(select(Goal).where(Goal.user_id == user.id))
        if goals.progress(goal.start_value, goal.target_value, goals.current_value(goal, data, today.isoformat())) == 1
    )

    from app.services import achievements
    bonus = achievements.xp_earned(db, user)
    xp = activity + quests + GOAL_XP * reached + bonus + path_xp + book_xp + skill_info['xp']
    level = level_for(xp)
    return {
        'level': level,
        'title': title_for(level),
        'next_title': next((f"{name} at LV {start}" for start, name in TITLES if start > level), None),
        'xp': xp,
        'level_start_xp': xp_for_level(level),
        'next_level_xp': xp_for_level(level + 1),
        'today_xp': sum(value for _, value in today_items),
        'today': [{'reason': reason, 'xp': value} for reason, value in today_items],
        'sources': {'activity': activity, 'quests': quests, 'goals': GOAL_XP * reached, 'achievements': bonus, 'paths': path_xp, 'books': book_xp, 'skills': skill_info['xp']},
        'history': history,
        'per_day': per_day,  # {day: XP from activity, paths, books and skills}; for the growth timeline, not in /stats/level
    }
