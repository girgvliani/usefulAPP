"""The journal: write about your day in your own words; Gemini finds what it logs, you confirm it.

An entry can log three things:
- field: a day value the check-in also has (sleep hours, learning minutes, mood, push-ups…)
- sub:   one of your sub-classes that you answer yourself (most come from paths: "Pages written")
- skill: practice of a hidden skill (skill_library.py), which unlocks it the first time; or a new skill
         of your own when nothing in the catalogue fits

Entries keep the items they logged. The day's `journal` values are summed up from all its entries each
time one is saved or deleted, so deleting an entry takes its values back. Amounts add up over the day's
entries (two runs: both distances); ratings, yes/no and things like weight keep the latest.
"""

import json
import logging
from datetime import date

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import DailyLog, JournalEntry, SubClass, User, UserSkill
from app.schemas import DailyLogIn
from app.services import daily_logs, gemini, log_fields, skills, sub_classes
from app.services.skill_library import AREAS, CATALOGUE

logger = logging.getLogger("life_rpg")

MAX_TEXT = 4000
MAX_ITEMS = 30
# Day values an entry may set: what you'd type in the check-in, plus runs (phones often miss them)
WRITABLE = {(s, k): (label, unit, kind) for s, k, label, unit, kind, source, _ in log_fields.FIELDS
            if source in ('checkin', 'both')}
WRITABLE[('body', 'run_km')] = ('Running distance', 'km', 'decimal')
WRITABLE[('body', 'longest_run_km')] = ('Longest run', 'km', 'decimal')
LATEST = {('sleep', 'hours'), ('body', 'weight_kg')}  # a second mention corrects the first
HIGHEST = {('body', 'max_pushups'), ('body', 'longest_run_km')}


class ReadError(Exception):
    def __init__(self, message: str, busy: bool = False):
        super().__init__(message)
        self.busy = busy


def _subs(db: Session, user: User) -> list[SubClass]:
    """Your sub-classes you answer yourself (the others read a day value, which a field item sets)"""
    return [s for s in sub_classes.custom_subs(db, user, active_only=True) if s.kind != 'field']


def _path_names() -> dict:
    from app.services.paths import PATHS
    return {key: p.name for key, p in PATHS.items()}


# ---- Reading an entry

PROMPT = """You turn a personal journal entry into logs for a habit-tracking role-playing game.
The entry is about {day}. Log only what the person says they actually did or what happened that day:
never guess, never log plans ("I want to start running") or other people's activities.

Return items of these kinds:
- "field": a day value from FIELDS. target is its key (e.g. "sleep.hours"), value is a number in its unit;
  yes/no is 1 or 0; ratings are 1-5 (mood 1 low…5 great, energy 1 drained…5 full, stress 1 calm…5 very
  stressed: only when the entry clearly says how they felt). Hours as decimals (1h30 = 1.5).
- "sub": one of the person's own trackers from SUBS. target is its id, value in its unit (yes/no is 1).
  Prefer a SUB over a FIELD when both fit.
- "skill": practising a hobby or skill from SKILLS (playing guitar, cooking a meal, a chess game, a
  Spanish lesson). target is the skill key, value is minutes (0 when the entry doesn't say).
  Things FIELDS or SUBS already cover are not skills (running is body.run_km, meditation is
  mind.meditation_min, work hours are work.total), but a specific sport, instrument or language is.
- "new_skill": a real hobby or skill they practised that nothing in SKILLS fits (e.g. pottery wheel
  throwing is "pottery", so not new; "beekeeping" is new). name: 1-3 words, Title Case; icon: one
  emoji; area: one of {areas}; value: minutes (0 if unknown). Never for chores, commuting, eating,
  sleeping, scrolling or their normal job.
evidence: the few words of the entry that show it (copied as written).

FIELDS (key: label, unit):
{fields}

SUBS (id: name, unit, kind):
{subs}

SKILLS (key: name):
{skills}

ENTRY:
{text}"""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "kind": {"type": "STRING", "enum": ["field", "sub", "skill", "new_skill"]},
                    "target": {"type": "STRING"},
                    "value": {"type": "NUMBER"},
                    "name": {"type": "STRING"},
                    "icon": {"type": "STRING"},
                    "area": {"type": "STRING"},
                    "evidence": {"type": "STRING"},
                },
                "required": ["kind", "target", "value", "evidence"],
            },
        },
    },
    "required": ["items"],
}


def _prompt(db: Session, user: User, day: date, text: str) -> str:
    paths = _path_names()
    fields = "\n".join(f"{s}.{k}: {label}{f', {unit}' if unit else ''}{' (yes/no)' if kind == 'yesno' else ' (1-5)' if kind == 'rating' else ''}"
                       for (s, k), (label, unit, kind) in WRITABLE.items())
    subs = "\n".join(f"{s.id}: {s.name}{f' (path {paths[s.path_key]})' if s.path_key in paths else ''}, {s.unit or ''}, {s.kind}"
                     for s in _subs(db, user)) or "(none)"
    mine = [s for s in skills.owned(db, user).values() if s.custom]
    skill_lines = "\n".join([f"{k}: {v['name']}" for k, v in CATALOGUE.items()] + [f"{s.key}: {s.name}" for s in mine])
    return PROMPT.format(day=day.isoformat(), areas=", ".join(AREAS), fields=fields, subs=subs, skills=skill_lines,
                         text=text[:MAX_TEXT])


def read(db: Session, user: User, day: date, text: str) -> list[dict]:
    """What the entry logs, ready for the review card (nothing is saved)"""
    if not settings.gemini_api_key:
        raise ReadError("Journal reading isn't set up on the server (no GEMINI_API_KEY)")
    response = gemini.ask_models([{"text": _prompt(db, user, day, text)}], SCHEMA, temperature=0.1)
    if response is None or response.status_code in gemini.BUSY:
        raise ReadError("Google's reader is busy right now; try again in a minute", busy=True)
    if response.status_code != 200:
        logger.warning("Gemini %s: %s", response.status_code, response.text[:500])
        raise ReadError("The free daily limit for reading is used up; try later" if response.status_code == 429
                        else f"The reader failed ({response.status_code})", busy=response.status_code == 429)
    try:
        raw = json.loads(response.json()["candidates"][0]["content"]["parts"][0]["text"])["items"]
    except (KeyError, IndexError, ValueError, TypeError) as e:
        raise ReadError("The reader gave an answer we couldn't use") from e
    return proposal(db, user, raw)


def proposal(db: Session, user: User, raw: list[dict]) -> list[dict]:
    """Gemini's items checked against what really exists, with labels for the review card. Anything it
    made up (an unknown field or sub-class) is dropped."""
    items = []
    for item in raw[:MAX_ITEMS]:
        kind, target, evidence = item.get("kind"), str(item.get("target") or ""), str(item.get("evidence") or "")[:200]
        value = item.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        if kind == "field":
            target = target.replace("/", ".")
            new = {"type": "field", "target": target, "value": value}
        elif kind == "sub":
            new = {"type": "sub", "target": target, "value": value}
        elif kind == "skill":
            new = {"type": "skill", "target": target, "value": value}
        elif kind == "new_skill":
            new = {"type": "skill", "target": skills.custom_key(str(item.get("name") or target)), "value": value,
                   "name": str(item.get("name") or target)[:40], "icon": str(item.get("icon") or "✨")[:8],
                   "area": item.get("area") if item.get("area") in AREAS else "home"}
        else:
            continue
        checked = check(db, user, [new])
        if checked:
            items.append({**checked[0], "evidence": evidence})
    return _merge_duplicates(items)


def _merge_duplicates(items: list[dict]) -> list[dict]:
    """One item per target: two mentions of guitar in one entry are one practice"""
    seen: dict[tuple, dict] = {}
    for item in items:
        key = (item["type"], item["target"])
        if key in seen:
            seen[key]["value"] = _combine(item, [seen[key]["value"], item["value"]])
        else:
            seen[key] = item
    return list(seen.values())


# ---- Checking what's saved

def check(db: Session, user: User, items: list[dict]) -> list[dict]:
    """Items as they're stored, with what the app shows: label, icon, unit, and for skills whether this
    unlocks them. Unknown targets and out-of-range values are dropped."""
    subs = {str(s.id): s for s in _subs(db, user)}
    mine = skills.owned(db, user)
    out = []
    for item in items[:MAX_ITEMS]:
        kind, target, value = item.get("type"), str(item.get("target") or ""), item.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
            continue
        if kind == "field":
            section, _, key = target.partition(".")
            if (section, key) not in WRITABLE:
                continue
            label, unit, field_kind = WRITABLE[(section, key)]
            value = bool(value) if field_kind == 'yesno' else round(value) if field_kind in ('whole', 'rating') else round(float(value), 2)
            try:
                DailyLogIn.model_validate({section: {key: value}})
            except ValidationError:
                continue
            out.append({"type": "field", "target": target, "value": value, "label": label, "unit": unit, "kind": field_kind})
        elif kind == "sub":
            sub = subs.get(target)
            if sub is None:
                continue
            value = bool(value) if sub.kind == 'yesno' else max(1, min(5, round(value))) if sub.kind == 'rating' else round(float(value), 2)
            if not isinstance(value, bool) and value > 1_000_000:
                continue
            out.append({"type": "sub", "target": target, "value": value, "label": sub.name, "icon": sub.icon,
                        "unit": sub.unit or "", "kind": sub.kind, "path_key": sub.path_key})
        elif kind == "skill":
            minutes = min(24 * 60, round(float(value)))
            if target in CATALOGUE:
                info = CATALOGUE[target]
                name, icon, area, custom = info['name'], info['icon'], info['area'], False
            elif target in mine:
                name, icon, area, custom = mine[target].name, mine[target].icon, mine[target].area, mine[target].custom
            elif target.startswith(skills.CUSTOM_PREFIX) and (item.get("name") or item.get("label")):
                # a new skill of your own: named by the reader (name), or as the review card shows it (label)
                name, icon = str(item.get("name") or item["label"]).strip()[:40], str(item.get("icon") or "✨")[:8]
                area, custom = item.get("area") if item.get("area") in AREAS else "home", True
                if not name:
                    continue
            else:
                continue
            out.append({"type": "skill", "target": target, "value": minutes, "label": name, "icon": icon, "area": area,
                        "custom": custom, "unit": "min", "unlocks": target not in mine})
    return out


# ---- Saving

def _combine(item: dict, values: list):
    """A day's values for one target from several entries"""
    if item["type"] == "field":
        section, _, key = item["target"].partition(".")
        if (section, key) in HIGHEST:
            return max(values)
        if (section, key) in LATEST or item.get("kind") in ('rating', 'yesno'):
            return values[-1]
    elif item.get("kind") in ('rating', 'yesno'):
        return values[-1]
    total = sum(values)
    return round(total, 2) if isinstance(total, float) else total


def recompute(db: Session, user: User, day: date) -> None:
    """The day's journal values, summed up from its entries"""
    entries = list(db.scalars(select(JournalEntry).where(JournalEntry.user_id == user.id, JournalEntry.day == day)
                              .order_by(JournalEntry.created_at, JournalEntry.id)))
    found: dict[tuple, tuple[dict, list]] = {}
    for entry in entries:
        for item in entry.items:
            found.setdefault((item["type"], item["target"]), (item, []))[1].append(item["value"])
    values: dict[str, dict] = {}
    for (kind, target), (item, seen) in found.items():
        value = _combine(item, seen)
        if kind == "field":
            section, _, key = target.partition(".")
            values.setdefault(section, {})[key] = value
        elif kind == "sub":
            values.setdefault("custom", {})[target] = value
        else:
            values.setdefault("skills", {})[target] = value
    log = daily_logs.get_log(db, user, day)
    if log is None:
        if not values:
            return
        log = DailyLog(user_id=user.id, date=day, auto={}, manual={}, journal={})
        db.add(log)
    log.journal = values  # a new dict, so the JSON column is saved
    if daily_logs.is_empty(log):
        db.delete(log)


def save(db: Session, user: User, day: date, text: str, items: list[dict]) -> tuple[JournalEntry, list[dict]]:
    """The entry with the items you confirmed; returns it and the skills it unlocked"""
    checked = _merge_duplicates(check(db, user, items))
    for item in checked:
        if item["type"] == "skill" and not item["value"]:
            item["value"] = skills.DEFAULT_MINUTES
    if sum(1 for s in skills.owned(db, user).values() if s.custom) + sum(
            1 for i in checked if i["type"] == "skill" and i["custom"] and i["unlocks"]) > skills.MAX_CUSTOM:
        raise ValueError(f"You can have up to {skills.MAX_CUSTOM} skills of your own")
    stored = [{k: v for k, v in i.items() if k in ("type", "target", "value", "label", "icon", "unit", "kind")} for i in checked]
    entry = JournalEntry(user_id=user.id, day=day, text=text[:MAX_TEXT], items=stored)
    db.add(entry)
    db.flush()
    unlocked = []
    for item in checked:
        if item["type"] == "skill" and item["unlocks"]:
            skill = skills.unlock(db, user, item["target"], day, entry.id, item["label"], item["icon"], item["area"])
            unlocked.append({"key": skill.key, "name": skill.name, "icon": skill.icon, "area": skill.area, "custom": skill.custom})
    recompute(db, user, day)
    db.commit()
    db.refresh(entry)
    return entry, unlocked


def delete(db: Session, user: User, entry: JournalEntry) -> None:
    """Takes its values off the day. A skill it unlocked hides again, unless another entry practised it."""
    day, entry_id = entry.day, entry.id
    db.delete(entry)
    db.flush()
    for skill in list(db.scalars(select(UserSkill).where(UserSkill.user_id == user.id, UserSkill.entry_id == entry_id))):
        first = next((other for other in db.scalars(select(JournalEntry).where(JournalEntry.user_id == user.id)
                                                    .order_by(JournalEntry.day, JournalEntry.id))
                      if any(item["type"] == "skill" and item["target"] == skill.key for item in other.items)), None)
        if first is None:
            db.delete(skill)
        else:  # found again by the first entry that still mentions it
            skill.entry_id, skill.unlocked_on = first.id, first.day
    recompute(db, user, day)
    db.commit()


def view(entry: JournalEntry) -> dict:
    return {"id": entry.id, "day": entry.day.isoformat(), "text": entry.text, "items": entry.items,
            "created_at": entry.created_at.isoformat() if entry.created_at else None}


def recent(db: Session, user: User, limit: int, before: date | None = None) -> list[dict]:
    query = select(JournalEntry).where(JournalEntry.user_id == user.id)
    if before:
        query = query.where(JournalEntry.day < before)
    query = query.order_by(JournalEntry.day.desc(), JournalEntry.created_at.desc(), JournalEntry.id.desc()).limit(limit)
    return [view(e) for e in db.scalars(query)]
