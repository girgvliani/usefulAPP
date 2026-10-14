"""What moves your mind: your own days compared, e.g. deep work on days with heavy reels against days
under your budget, or tomorrow's mood after a short night. Only your data, last 90 days; a pattern
shows once both sides have enough days and the gap is big enough to matter. It's correlation in your
own life, not proof of cause (the app says so).
"""
from datetime import date, timedelta
from statistics import mean
from typing import Callable

from sqlalchemy.orm import Session

from app.models import User
from app.services import daily_logs, profiles

DAYS = 90
MIN_DAYS = 4  # per side
MIN_GAP = {'h': 0.15, '/5': 0.3, 'min': 0.15}  # hours and minutes: relative gap; ratings: points


def _get(entry: dict, section: str, key: str):
    v = (entry or {}).get(section, {}).get(key)
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _compare(logs: dict, pick_a: Callable, pick_b: Callable, outcome: Callable, shift: int = 0):
    """Mean outcome on A days and on B days (outcome read `shift` days later); None if a side is short"""
    sides: dict[str, list[float]] = {'a': [], 'b': []}
    for day, entry in logs.items():
        later = (date.fromisoformat(day) + timedelta(days=shift)).isoformat()
        value = outcome(logs.get(later)) if later in logs else None
        if value is None:
            continue
        if pick_a(entry):
            sides['a'].append(value)
        elif pick_b(entry):
            sides['b'].append(value)
    if len(sides['a']) < MIN_DAYS or len(sides['b']) < MIN_DAYS:
        return None
    return {'a': (mean(sides['a']), len(sides['a'])), 'b': (mean(sides['b']), len(sides['b']))}


def _fmt(value: float, unit: str) -> str:
    if unit == 'h':
        return f'{value:.1f} h'
    if unit == 'min':
        return f'{value:.0f} min'
    return f'{value:.1f}/5'


def compute(db: Session, user: User) -> dict:
    today = profiles.today(db, user)
    budget = profiles.reels_budget(profiles.get_profile(db, user))
    logs = {log.date.isoformat(): daily_logs.merged(log) for log in daily_logs.list_logs(db, user, today - timedelta(days=DAYS), today)}

    reels = lambda e: _get(e, 'screen', 'short_video_min')
    heavy = max(60, 2 * budget)
    sleep = lambda e: _get(e, 'sleep', 'hours')
    deep = lambda e: _get(e, 'work', 'deep')
    mood = lambda e: _get(e, 'mind', 'mood')
    stress = lambda e: _get(e, 'mind', 'stress')
    moved = lambda e: (_get(e, 'body', 'active_min') or 0) >= 30 or (_get(e, 'body', 'steps') or 0) >= 8000
    still = lambda e: (_get(e, 'body', 'active_min') is not None or _get(e, 'body', 'steps') is not None) \
        and (_get(e, 'body', 'active_min') or 0) < 15 and (_get(e, 'body', 'steps') or 0) < 4000

    # (key, icon, a: label + test, b: label + test, outcome: label + reader + unit + higher-is-better, days later)
    questions = [
        ('reels_deep', '📱', (f'reels under your {budget} min', lambda e: reels(e) is not None and reels(e) <= budget),
         (f'{heavy}+ min of reels', lambda e: (reels(e) or 0) >= heavy), ('your deep work', deep, 'h', True), 0),
        ('reels_mood', '📱', (f'reels under your {budget} min', lambda e: reels(e) is not None and reels(e) <= budget),
         (f'{heavy}+ min of reels', lambda e: (reels(e) or 0) >= heavy), ('your mood the next day', mood, '/5', True), 1),
        ('sleep_mood', '😴', ('7+ h of sleep', lambda e: (sleep(e) or 0) >= 7), ('under 6 h of sleep', lambda e: sleep(e) is not None and sleep(e) < 6),
         ('your mood', mood, '/5', True), 0),
        ('sleep_deep', '😴', ('7+ h of sleep', lambda e: (sleep(e) or 0) >= 7), ('under 6 h of sleep', lambda e: sleep(e) is not None and sleep(e) < 6),
         ('your deep work', deep, 'h', True), 0),
        ('move_mood', '🏃', ('30+ active min or 8,000+ steps', moved), ('hardly moving', still), ('your mood', mood, '/5', True), 0),
        ('deep_mood', '🧠', ('2+ h of deep work', lambda e: (deep(e) or 0) >= 2), ('under 30 min of deep work', lambda e: deep(e) is not None and deep(e) < 0.5),
         ('your mood', mood, '/5', True), 0),
        ('move_stress', '🏃', ('30+ active min or 8,000+ steps', moved), ('hardly moving', still), ('your stress', stress, '/5', False), 0),
        ('reels_sleep', '📱', (f'reels under your {budget} min', lambda e: reels(e) is not None and reels(e) <= budget),
         (f'{heavy}+ min of reels', lambda e: (reels(e) or 0) >= heavy), ('your sleep that night', sleep, 'h', True), 1),
    ]
    found = []
    for key, icon, (a_label, a_test), (b_label, b_test), (what, read, unit, higher), shift in questions:
        result = _compare(logs, a_test, b_test, read, shift)
        if not result:
            continue
        (a, a_n), (b, b_n) = result['a'], result['b']
        gap = abs(a - b) if unit == '/5' else (abs(a - b) / max(a, b) if max(a, b) > 0 else 0)
        if gap < MIN_GAP[unit]:
            continue
        good_side = 'a' if (a > b) == higher else 'b'
        found.append({
            'key': key, 'icon': icon, 'outcome': what.removeprefix('your '), 'unit': unit, 'higher_is_better': higher, 'better': good_side,
            'a': {'label': a_label, 'value': round(a, 2), 'days': a_n, 'text': _fmt(a, unit)},
            'b': {'label': b_label, 'value': round(b, 2), 'days': b_n, 'text': _fmt(b, unit)},
            'text': f"On days with {b_label}, {what} was {_fmt(b, unit)}, against {_fmt(a, unit)} on days with {a_label}.",
            'strength': round(gap / (4 if unit == '/5' else 1), 3),
        })
    found.sort(key=lambda f: -f['strength'])

    def logged(read) -> int:
        return sum(1 for e in logs.values() if read(e) is not None)
    needs = []
    if logged(mood) < 2 * MIN_DAYS:
        needs.append('Rate your mood in the check-in on more days: most patterns compare against it.')
    if logged(reels) < 2 * MIN_DAYS:
        needs.append('Reels need phone data: allow usage access in Settings on your Android phone.')
    if logged(deep) < 2 * MIN_DAYS:
        needs.append('Time your work with the work timer, so deep work shows up day by day.')
    return {'days': len(logs), 'budget': budget, 'findings': found, 'needs': needs}
