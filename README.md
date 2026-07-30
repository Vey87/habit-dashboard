# Where did my month go — a habit dashboard

Log a few daily habits and watch the month fill in, cell by cell. The app
turns raw daily entries into the things you'd otherwise never notice:
**current and best streaks, hit-rate over 30 days, a month-at-a-glance grid,
and a trend line** for measured habits.

**Live demo:** https://habits.tonyvt.com — no signup. On an empty board, click
**Load example data** to see a filled-in month instantly.

## What it does

- **Two kinds of habit.** Yes/no (did I exercise?) or a measured number
  (hours slept, minutes of screen time, glasses of water).
- **Goals with a direction.** "At least" for things you want more of (sleep,
  water); "at most" for things you want less of (screen time). A day counts as
  hit only if it's on the right side of the goal.
- **The month grid** is the centerpiece: trailing 30 days laid out as weekday
  columns so it reads like a calendar. Click any cell to log that day — a
  yes/no habit cycles done → skipped → clear; a number habit opens an inline
  input. Today is ringed; hit days fill with the habit's color, missed days
  show a faint dot.
- **Streaks & trends.** Current streak (a not-yet-logged *today* doesn't break
  it), best-ever streak, 30-day hit rate, average, and a trend line with a
  dashed goal marker.

## How it's built

```
browser (vanilla JS)  ──HTTP/JSON──►  FastAPI  ──►  SQLite
  month grid + SVG charts             analysis.py    habits + entries
                                      (streaks,       (1 row per habit-day)
                                       completion)
```

- **`analysis.py` is the interesting part** — pure functions over
  `(habit, {date: value})` that compute streaks and completion, kept separate
  from HTTP and storage so the logic is easy to read and test.
- **Charts are hand-rolled SVG** — the month grid and the trend line, no chart
  library. Habit colors come from a colorblind-checked categorical palette,
  one fixed hue per habit.
- **No build step** on the frontend: one HTML file, one CSS file, ~350 lines
  of plain JS.

## Privacy & security

- No accounts. Each browser gets an anonymous session cookie; **every query is
  scoped to that session**, so visitors only ever see their own data.
- All SQL is parameterized; every write checks session ownership first.
- Inputs are validated with typed limits (dates by format, numbers by range,
  habit kind/direction against allow-lists); habit names render through
  `textContent`, never `innerHTML`.
- Runs behind nginx, which adds a self-only Content-Security-Policy.
- Idle sessions are purged after 120 days — it's a demo, not a vault.

## Run it locally

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/uvicorn app.main:app --reload
# open http://127.0.0.1:8000
```

## Deploy (how the live instance runs)

An LXC container behind nginx with a Let's Encrypt cert, under PM2:

```bash
pm2 start venv/bin/python --name habit-dashboard --cwd $(pwd) \
    -- -m uvicorn app.main:app --host 0.0.0.0 --port 8101
```

---

Built by [Tony Greenwood](https://tonyvt.com) — part of a series of small,
live, useful tools with public source. MIT licensed.
