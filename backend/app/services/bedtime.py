"""The bedtime goal: be asleep by a time you choose. A night belongs to the day you wake up (like the
sleep hours). It counts as kept when the phone's sleep data has you asleep by then, 30 minutes of grace
included, or when you tick "in bed by your bedtime" in the check-in (which wins either way).
"""
GRACE_MIN = 30


def _evening_minutes(hhmm: str) -> int:
    """Minutes after noon, so 23:30 (690) comes before 00:30 (750)"""
    h, m = (int(x) for x in hhmm.split(":"))
    return (h * 60 + m - 720) % 1440


def kept(entry: dict, target: str | None) -> bool | None:
    """True / False for a night with data, None without (or without a goal)"""
    if not target:
        return None
    sleep = (entry or {}).get("sleep", {})
    if isinstance(sleep.get("on_time"), bool):
        return sleep["on_time"]
    bed = sleep.get("bed")
    if not isinstance(bed, str) or ":" not in bed:
        return None
    return _evening_minutes(bed) <= _evening_minutes(target) + GRACE_MIN
