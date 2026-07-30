"""SQLite storage for habits and their daily entries.

Everything is scoped to a browser session (anonymous cookie), so each visitor
only ever sees their own habits. This is a demo app, not a system of record:
sessions with no activity for RETENTION_DAYS are purged.

Two habit kinds:
- 'bool'   : did it / didn't (value stored as 1.0 / 0.0)
- 'number' : a measured quantity (hours slept, minutes of screen time, …)

A goal + direction defines "a good day":
- direction 'at_least' : value >= goal  (exercise minutes, hours slept)
- direction 'at_most'  : value <= goal  (screen time — less is better)
For bool habits the goal is implicitly 1 with direction 'at_least'.
"""
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "habits.db"
RETENTION_DAYS = 120

_last_purge = 0.0


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS habits (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session    TEXT NOT NULL,
                name       TEXT NOT NULL,
                kind       TEXT NOT NULL DEFAULT 'bool',    -- 'bool' | 'number'
                unit       TEXT NOT NULL DEFAULT '',
                goal       REAL NOT NULL DEFAULT 1,
                direction  TEXT NOT NULL DEFAULT 'at_least', -- 'at_least' | 'at_most'
                slot       INTEGER NOT NULL DEFAULT 0,        -- color slot 0..7
                sort       INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS entries (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
                date     TEXT NOT NULL,          -- ISO yyyy-mm-dd
                value    REAL NOT NULL,
                UNIQUE(habit_id, date)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_habits_session ON habits(session)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_habit ON entries(habit_id)")
    purge_old()


def purge_old() -> None:
    """Delete habits (and cascade their entries) for sessions gone quiet."""
    global _last_purge
    if _last_purge and time.time() - _last_purge < 86400:
        return
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
    with connect() as conn:
        stale = conn.execute(
            """
            SELECT h.session FROM habits h
            GROUP BY h.session
            HAVING MAX(h.created_at) < ?
               AND COALESCE(MAX((SELECT MAX(date) FROM entries e WHERE e.habit_id = h.id)), '') < ?
            """,
            (cutoff, cutoff[:10]),
        ).fetchall()
        for row in stale:
            conn.execute("DELETE FROM habits WHERE session = ?", (row["session"],))
    _last_purge = time.time()


# ----------------------------------------------------------------- habits

def list_habits(session: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM habits WHERE session = ? ORDER BY sort, id", (session,)
        ).fetchall()
    return [_habit_public(r) for r in rows]


def create_habit(session: str, name: str, kind: str, unit: str,
                 goal: float, direction: str) -> dict:
    created = datetime.now(timezone.utc).isoformat()
    with connect() as conn:
        used = {r["slot"] for r in conn.execute(
            "SELECT slot FROM habits WHERE session = ?", (session,))}
        slot = next((s for s in range(8) if s not in used), len(used) % 8)
        nextsort = conn.execute(
            "SELECT COALESCE(MAX(sort), 0) + 1 FROM habits WHERE session = ?", (session,)
        ).fetchone()[0]
        cur = conn.execute(
            "INSERT INTO habits (session, name, kind, unit, goal, direction, slot, sort, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session, name, kind, unit, goal, direction, slot, nextsort, created),
        )
        row = conn.execute("SELECT * FROM habits WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _habit_public(row)


def update_habit(session: str, habit_id: int, name: str, unit: str,
                 goal: float, direction: str) -> dict | None:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE habits SET name = ?, unit = ?, goal = ?, direction = ?"
            " WHERE id = ? AND session = ?",
            (name, unit, goal, direction, habit_id, session),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
    return _habit_public(row)


def delete_habit(session: str, habit_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "DELETE FROM habits WHERE id = ? AND session = ?", (habit_id, session)
        )
        return cur.rowcount > 0


def _owns(conn: sqlite3.Connection, session: str, habit_id: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM habits WHERE id = ? AND session = ?", (habit_id, session)
    ).fetchone() is not None


# ----------------------------------------------------------------- entries

def set_entry(session: str, habit_id: int, day: str, value: float | None) -> bool:
    """Upsert (or clear, when value is None) one day's value. False if not owner."""
    with connect() as conn:
        if not _owns(conn, session, habit_id):
            return False
        if value is None:
            conn.execute("DELETE FROM entries WHERE habit_id = ? AND date = ?", (habit_id, day))
        else:
            conn.execute(
                "INSERT INTO entries (habit_id, date, value) VALUES (?, ?, ?)"
                " ON CONFLICT(habit_id, date) DO UPDATE SET value = excluded.value",
                (habit_id, day, value),
            )
        return True


def entries_since(session: str, days: int) -> dict[int, dict[str, float]]:
    """{habit_id: {date: value}} for the trailing window, this session only."""
    start = (date.today() - timedelta(days=days - 1)).isoformat()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT e.habit_id, e.date, e.value
            FROM entries e JOIN habits h ON h.id = e.habit_id
            WHERE h.session = ? AND e.date >= ?
            """,
            (session, start),
        ).fetchall()
    out: dict[int, dict[str, float]] = {}
    for r in rows:
        out.setdefault(r["habit_id"], {})[r["date"]] = r["value"]
    return out


# ----------------------------------------------------------------- shaping

def _habit_public(row: sqlite3.Row) -> dict:
    data = dict(row)
    data.pop("session", None)
    return data
