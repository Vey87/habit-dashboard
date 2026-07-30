"""Turn raw daily entries into the numbers the dashboard shows:
current/best streaks, completion rate, and a per-day "met the goal" series.

Kept separate from db.py and main.py because this is the interesting part —
pure functions over (habit, {date: value}), easy to reason about and test.
"""
from datetime import date, timedelta


def meets_goal(value: float, goal: float, direction: str) -> bool:
    return value <= goal if direction == "at_most" else value >= goal


def day_series(habit: dict, entries: dict[str, float], days: int) -> list[dict]:
    """One row per day in the trailing window (oldest first):
    {date, value|None, met}. `met` is False on days with no entry."""
    today = date.today()
    series = []
    for offset in range(days - 1, -1, -1):
        d = (today - timedelta(days=offset)).isoformat()
        value = entries.get(d)
        series.append({
            "date": d,
            "value": value,
            "met": value is not None and meets_goal(value, habit["goal"], habit["direction"]),
        })
    return series


def streaks(habit: dict, entries: dict[str, float]) -> dict:
    """Current and best run of consecutive goal-met days.

    The current streak counts back from today, but a not-yet-logged *today*
    doesn't break it — you still have the rest of the day to log. It only
    breaks on a past day that was logged-and-missed or left empty.
    """
    if not entries:
        return {"current": 0, "best": 0}

    today = date.today()
    first = date.fromisoformat(min(entries))

    # best streak: scan every day from first entry to today
    best = run = 0
    d = first
    while d <= today:
        hit = (v := entries.get(d.isoformat())) is not None and \
            meets_goal(v, habit["goal"], habit["direction"])
        run = run + 1 if hit else 0
        best = max(best, run)
        d += timedelta(days=1)

    # current streak: walk backwards from today
    current = 0
    d = today
    if d.isoformat() not in entries:      # today not logged yet — start at yesterday
        d -= timedelta(days=1)
    while d >= first:
        v = entries.get(d.isoformat())
        if v is not None and meets_goal(v, habit["goal"], habit["direction"]):
            current += 1
            d -= timedelta(days=1)
        else:
            break

    return {"current": current, "best": best}


def summarize(habit: dict, entries: dict[str, float], days: int) -> dict:
    series = day_series(habit, entries, days)
    logged = [d for d in series if d["value"] is not None]
    met = [d for d in series if d["met"]]
    values = [d["value"] for d in logged]
    return {
        **habit,
        "series": series,
        "streak": streaks(habit, entries),
        "logged_days": len(logged),
        "met_days": len(met),
        "completion": round(len(met) / days, 3),
        "average": round(sum(values) / len(values), 2) if values else None,
    }
