"""Hidden skills: found by doing them (a journal entry that mentions guitar unlocks Guitar), then levelled
up by practice. The catalogue is skill_library.py; anything else can become your own skill.

Practice lives in the day logs' journal values: {"skills": {key: minutes}}, plus time on study books
(services/study.py: Science for the 1965 technology book). XP: SKILL_XP a day you
practised plus a minute bonus (capped), and UNLOCK_XP the day a skill is found. A skill's own level
grows like the global one, just on a smaller step.
"""

import re
from datetime import date, timedelta
from math import floor, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import UserSkill, User
from app.services.skill_library import AREAS, CATALOGUE, SKILLS

SKILL_XP = 10  # a day you practised
MINUTE_BONUS_EVERY = 3  # +1 XP per 3 minutes…
MINUTE_BONUS_CAP = 20  # …up to 20 (an hour)
UNLOCK_XP = 25
SKILL_STEP = 25  # level L of a skill takes 25·L·(L-1) XP: LV2 50, LV3 150, LV5 500, LV10 2,250
DEFAULT_MINUTES = 20  # when the entry doesn't say how long
MAX_CUSTOM = 60
CUSTOM_PREFIX = "my_"


def day_xp(minutes: float) -> int:
    return SKILL_XP + min(MINUTE_BONUS_CAP, int(minutes or 0) // MINUTE_BONUS_EVERY)


def level_for(xp: float) -> int:
    return 1 + floor((sqrt(1 + 4 * xp / SKILL_STEP) - 1) / 2)


def xp_for_level(level: int) -> int:
    return SKILL_STEP * level * (level - 1)


def custom_key(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "skill"
    return CUSTOM_PREFIX + slug


def owned(db: Session, user: User) -> dict[str, UserSkill]:
    return {s.key: s for s in db.scalars(select(UserSkill).where(UserSkill.user_id == user.id))}


def unlock(db: Session, user: User, key: str, day: date, entry_id: int | None,
           name: str | None = None, icon: str | None = None, area: str | None = None) -> UserSkill:
    """The skill from the catalogue (key), or your own (name, icon, area); found already: unchanged"""
    mine = owned(db, user)
    if key in mine:
        return mine[key]
    if key in CATALOGUE:
        item = CATALOGUE[key]
        row = UserSkill(user_id=user.id, key=key, name=item['name'], icon=item['icon'], area=item['area'],
                        custom=False, unlocked_on=day, entry_id=entry_id)
    else:
        row = UserSkill(user_id=user.id, key=key, name=(name or key)[:40], icon=(icon or '✨')[:8],
                        area=area if area in AREAS else 'home', custom=True, unlocked_on=day, entry_id=entry_id)
    db.add(row)
    db.flush()
    return row


def practice(days: dict) -> dict[str, dict[str, float]]:
    """{key: {day: minutes}} from the merged day logs ({day: entry})"""
    out: dict[str, dict[str, float]] = {}
    for day, entry in days.items():
        for key, minutes in (entry.get('skills') or {}).items():
            out.setdefault(key, {})[day] = minutes
    return out


def all_practice(db: Session, user: User, days: dict) -> dict[str, dict[str, float]]:
    """practice() plus the minutes spent on study books (services/study.py), added together"""
    from app.services import study
    out = practice(days)
    for key, per_day in study.practice(db, user).items():
        mine = out.setdefault(key, {})
        for day, minutes in per_day.items():
            mine[day] = (mine.get(day) or 0) + minutes
    return out


def summary(db: Session, user: User, days: dict) -> dict:
    """XP by day for the global level: [(reason, XP)] per day, and the total"""
    mine = owned(db, user)
    by_day: dict[str, list[tuple[str, int]]] = {}
    for key, per_day in all_practice(db, user, days).items():
        skill = mine.get(key)
        if skill is None:
            continue
        for day, minutes in per_day.items():
            by_day.setdefault(day, []).append((f"{skill.icon or '✨'} {skill.name}", day_xp(minutes)))
    for skill in mine.values():
        by_day.setdefault(skill.unlocked_on.isoformat(), []).append((f"Skill found: {skill.name}", UNLOCK_XP))
    return {'by_day': by_day, 'xp': sum(xp for items in by_day.values() for _, xp in items)}


def _card(skill: UserSkill, per_day: dict[str, float]) -> dict:
    xp = UNLOCK_XP + sum(day_xp(m) for m in per_day.values())
    level = level_for(xp)
    return {
        'key': skill.key, 'name': skill.name, 'icon': skill.icon, 'area': skill.area, 'custom': skill.custom,
        'unlocked_on': skill.unlocked_on.isoformat(), 'xp': xp, 'level': level,
        'level_start_xp': xp_for_level(level), 'next_level_xp': xp_for_level(level + 1),
        'days': len(per_day), 'minutes': round(sum(per_day.values())),
        'last_day': max(per_day) if per_day else skill.unlocked_on.isoformat(),
    }


def view(db: Session, user: User, days: dict) -> dict:
    """The Discover tree: every area with the skills you found (level, practice) and the ones still
    hidden (only a hint: the name stays a secret until you do it)"""
    mine = owned(db, user)
    done = all_practice(db, user, days)
    areas = []
    for area, (name, icon, class_key) in AREAS.items():
        found = sorted((_card(s, done.get(s.key, {})) for s in mine.values() if s.area == area),
                       key=lambda c: (-c['xp'], c['name']))
        hidden = [{'hint': item[3]} for item in SKILLS[area] if item[0] not in mine]
        areas.append({'key': area, 'name': name, 'icon': icon, 'class_key': class_key,
                      'found': found, 'hidden': hidden, 'total': len(found) + len(hidden)})
    catalogue_found = sum(1 for key in mine if key in CATALOGUE)
    return {
        'areas': areas,
        'found': catalogue_found, 'total': len(CATALOGUE), 'own': sum(1 for s in mine.values() if s.custom),
        'xp': {'day': SKILL_XP, 'unlock': UNLOCK_XP, 'minute_bonus_cap': MINUTE_BONUS_CAP},
    }


# ---- The skill tree (the app draws it in pixels)
#
# Trunk: one ring for every week your Discipline was great (GREAT_DISCIPLINE or more at the week's end);
# rings never go away. Branches: a limb for each area you found skills in, a branch per skill; a branch
# is as long as the skill's level and gains a ring for every week you practised it STRONG_DAYS+ days.
# Leaves: what you've learned (learning minutes, book chapters read, mind and language skills).

GREAT_DISCIPLINE = 70  # B or better
STRONG_DAYS = 4  # days practised in a week that thicken a branch
MAX_WEEKS = 52
LEAF_MINUTES = 4  # a leaf for every 4 minutes learned
CHAPTER_MINUTES = 15  # a chapter read counts as 15 minutes of learning
MAX_LEAVES = 700
LEARNING_AREAS = ('mind', 'words')
DRYING_DAYS = 7  # a branch not practised for a week: its leaves turn
DRY_DAYS = 14  # two weeks: the branch dries out


def _weeks_back(today: date, day: str) -> int:
    return (today - date.fromisoformat(day)).days // 7


def tree(db: Session, user: User, today: date) -> dict:
    from app.models import UserBook
    from app.services import character_stats, daily_logs, profiles

    rows = daily_logs.list_logs(db, user, date(2000, 1, 1), today)
    days = {row.date.isoformat(): daily_logs.merged(row) for row in rows}
    first = rows[0].date if rows else today
    weeks = min(MAX_WEEKS, (today - first).days // 7 + 1)

    # Trunk: Discipline at the end of each week (the stat already looks back 14 days)
    profile = profiles.get_profile(db, user)
    data = daily_logs.stats_input(db, user, today, start=today - timedelta(days=7 * (weeks - 1)))
    scores = []
    for w in range(weeks):
        end = (today - timedelta(days=7 * w)).isoformat()
        sheet = character_stats.character_sheet(data, end, profile.pushup_target, profile.sleep_target, profile.customization)
        scores.append(sheet['stats']['DIS']['score'])
    great = sum(1 for s in scores if s is not None and s >= GREAT_DISCIPLINE)

    # Branches
    mine = owned(db, user)
    done = all_practice(db, user, days)
    areas = []
    for area, (name, icon, _) in AREAS.items():
        branch = []
        for skill in sorted((s for s in mine.values() if s.area == area), key=lambda s: (s.unlocked_on, s.id)):
            per_day = done.get(skill.key, {})
            by_week: dict[int, int] = {}
            for day in per_day:
                by_week[_weeks_back(today, day)] = by_week.get(_weeks_back(today, day), 0) + 1
            card = _card(skill, per_day)
            branch.append({
                'key': skill.key, 'name': skill.name, 'icon': skill.icon, 'custom': skill.custom, 'level': card['level'],
                'strong_weeks': sum(1 for n in by_week.values() if n >= STRONG_DAYS),
                'days_this_week': by_week.get(0, 0), 'today': today.isoformat() in per_day,
                # how far into its level (the branch grows a little with every practice) and how long it's
                # waited (DRYING_DAYS: its leaves turn; DRY_DAYS: the branch dries out)
                'progress': round((card['xp'] - card['level_start_xp']) / max(1, card['next_level_xp'] - card['level_start_xp']), 2),
                'idle_days': (today - date.fromisoformat(card['last_day'])).days,
                'xp': card['xp'], 'days': card['days'], 'minutes': card['minutes'],
            })
        if branch:
            areas.append({'key': area, 'name': name, 'icon': icon, 'skills': branch})

    # Leaves
    learned = sum((entry.get('mind') or {}).get('learning_min') or 0 for entry in days.values())
    learned += sum(m for key, per_day in done.items() if key in mine and mine[key].area in LEARNING_AREAS for m in per_day.values())
    chapters = sum(len(b.chapters_read or {}) for b in db.scalars(select(UserBook).where(UserBook.user_id == user.id)))
    week_ago = (today - timedelta(days=6)).isoformat()
    fresh = any(((entry.get('mind') or {}).get('learning_min') or 0) > 0 for day, entry in days.items() if day >= week_ago) or any(
        day >= week_ago for key, per_day in done.items() if key in mine and mine[key].area in LEARNING_AREAS for day in per_day)
    total = learned + CHAPTER_MINUTES * chapters
    return {
        'since': first.isoformat(), 'weeks': weeks,
        'trunk': {'rings': great, 'discipline': scores[0] if scores else None, 'great_at': GREAT_DISCIPLINE},
        'areas': areas,
        'leaves': {'count': min(MAX_LEAVES, round(total / LEAF_MINUTES)), 'minutes': round(learned), 'chapters': chapters, 'fresh': fresh},
        'rules': {'strong_days': STRONG_DAYS, 'leaf_minutes': LEAF_MINUTES, 'chapter_minutes': CHAPTER_MINUTES,
                  'drying_days': DRYING_DAYS, 'dry_days': DRY_DAYS},
    }
