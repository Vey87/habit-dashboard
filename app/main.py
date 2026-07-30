"""Where did my month go — a habit dashboard.

Log daily habits (boolean or measured), see streaks, completion rates, a
month-at-a-glance grid, and trend charts. FastAPI + SQLite + vanilla JS.

Security posture (same as the receipt tracker, applied from the start):
- anonymous cookie sessions; every query scoped to the session
- all SQL parameterized; ownership checked before any write
- strict input validation with typed limits
- runs behind nginx which adds a self-only Content-Security-Policy
"""
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import analysis, db

SESSION_COOKIE = "hd_session"
WINDOW_DAYS = 30
MAX_HABITS = 12
KINDS = {"bool", "number"}
DIRECTIONS = {"at_least", "at_most"}
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Where did my month go", docs_url=None, redoc_url=None)
db.init()


def _session_id(request: Request, response: Response) -> str:
    sid = request.cookies.get(SESSION_COOKIE, "")
    if not re.fullmatch(r"[0-9a-f]{32}", sid):
        sid = uuid.uuid4().hex
        response.set_cookie(
            SESSION_COOKIE, sid,
            max_age=60 * 60 * 24 * db.RETENTION_DAYS,
            httponly=True, samesite="lax", secure=True,
        )
    return sid


def _clean_habit_fields(payload: dict) -> dict:
    name = str(payload.get("name", "")).strip()[:60]
    if not name:
        raise HTTPException(422, "Give the habit a name.")
    kind = payload.get("kind", "bool")
    if kind not in KINDS:
        raise HTTPException(422, "Kind must be 'bool' or 'number'.")
    unit = str(payload.get("unit", "")).strip()[:16]
    direction = payload.get("direction", "at_least")
    if direction not in DIRECTIONS:
        raise HTTPException(422, "Direction must be 'at_least' or 'at_most'.")

    if kind == "bool":
        goal, unit, direction = 1.0, "", "at_least"
    else:
        try:
            goal = round(float(payload.get("goal", 1)), 2)
        except (TypeError, ValueError):
            raise HTTPException(422, "Goal must be a number.")
        if not (0 <= goal < 100_000):
            raise HTTPException(422, "Goal out of range.")
    return {"name": name, "kind": kind, "unit": unit, "goal": goal, "direction": direction}


@app.get("/api/dashboard")
def dashboard(request: Request, response: Response):
    sid = _session_id(request, response)
    db.purge_old()
    habits = db.list_habits(sid)
    entries = db.entries_since(sid, WINDOW_DAYS)
    cards = [analysis.summarize(h, entries.get(h["id"], {}), WINDOW_DAYS) for h in habits]
    return {"window_days": WINDOW_DAYS, "habits": cards}


@app.post("/api/habits")
def create_habit(payload: dict, request: Request, response: Response):
    sid = _session_id(request, response)
    if len(db.list_habits(sid)) >= MAX_HABITS:
        raise HTTPException(409, f"That's the limit ({MAX_HABITS} habits). Delete one first.")
    fields = _clean_habit_fields(payload)
    return db.create_habit(sid, **fields)


@app.patch("/api/habits/{habit_id}")
def edit_habit(habit_id: int, payload: dict, request: Request, response: Response):
    sid = _session_id(request, response)
    fields = _clean_habit_fields(payload)
    habit = db.update_habit(sid, habit_id, fields["name"], fields["unit"],
                            fields["goal"], fields["direction"])
    if habit is None:
        raise HTTPException(404, "Habit not found.")
    return habit


@app.delete("/api/habits/{habit_id}")
def remove_habit(habit_id: int, request: Request, response: Response):
    sid = _session_id(request, response)
    if not db.delete_habit(sid, habit_id):
        raise HTTPException(404, "Habit not found.")
    return {"deleted": habit_id}


@app.put("/api/habits/{habit_id}/entries/{day}")
def set_entry(habit_id: int, day: str, payload: dict, request: Request, response: Response):
    sid = _session_id(request, response)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise HTTPException(422, "Date must be yyyy-mm-dd.")

    raw = payload.get("value")
    if raw is None or raw == "":
        value = None
    else:
        try:
            value = round(float(raw), 2)
        except (TypeError, ValueError):
            raise HTTPException(422, "Value must be a number.")
        if not (0 <= value < 100_000):
            raise HTTPException(422, "Value out of range.")

    if not db.set_entry(sid, habit_id, day, value):
        raise HTTPException(404, "Habit not found.")
    return {"habit_id": habit_id, "date": day, "value": value}


@app.post("/api/seed-demo")
def seed_demo(request: Request, response: Response):
    """Populate an empty session with example habits + ~30 days of data, so a
    first-time visitor can see the full dashboard without logging a month by
    hand. Refuses if the session already has habits (no duplication/abuse)."""
    import math
    from datetime import date, timedelta

    sid = _session_id(request, response)
    if db.list_habits(sid):
        raise HTTPException(409, "You already have habits — delete them first to load the demo.")

    ex = db.create_habit(sid, "Exercise", "bool", "", 1, "at_least")
    sl = db.create_habit(sid, "Sleep", "number", "hrs", 7, "at_least")
    st = db.create_habit(sid, "Screen time", "number", "min", 120, "at_most")
    today = date.today()
    for i in range(30):
        d = (today - timedelta(days=i)).isoformat()
        if i < 6 or (i >= 9 and i % 2 == 0):
            db.set_entry(sid, ex["id"], d, 1)
        elif i in (7, 8):
            db.set_entry(sid, ex["id"], d, 0)
        db.set_entry(sid, sl["id"], d, round(7 + 1.1 * math.sin(i / 2.2), 1))
        db.set_entry(sid, st["id"], d, int(90 + i * 4 + 20 * math.sin(i)))
    return {"seeded": True}


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")
