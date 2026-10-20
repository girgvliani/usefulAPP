"""Hidden skills: found by doing them (a journal entry that mentions guitar unlocks Guitar), then levelled
up by practice. The catalogue is skill_library.py; anything else can become your own skill.

Practice lives in the day logs' journal values: {"skills": {key: minutes}}. XP: SKILL_XP a day you
practised plus a minute bonus (capped), and UNLOCK_XP the day a skill is found. A skill's own level
grows like the global one, just on a smaller step.
"""

import re
from datetime import date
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


def summary(db: Session, user: User, days: dict) -> dict:
    """XP by day for the global level: [(reason, XP)] per day, and the total"""
    mine = owned(db, user)
    by_day: dict[str, list[tuple[str, int]]] = {}
    for key, per_day in practice(days).items():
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
    done = practice(days)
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
