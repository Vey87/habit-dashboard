/* Where did my month go — frontend.
 * Plain JS. Fetches the dashboard, renders one card per habit (metrics +
 * month grid + trend chart), and handles logging by clicking grid cells.
 * All state lives server-side, scoped to the session cookie.
 */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const habitsEl = $("#habits");
const form = $("#habit-form");
const tooltip = $("#tooltip");
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

let WINDOW = 30;
let editingCell = null;   // guard against opening two editors at once

// ---------- utilities ----------

async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.status === 204 ? null : res.json();
}

const todayISO = () => new Date().toISOString().slice(0, 10);

function fmtValue(habit, value) {
  if (value == null) return "—";
  if (habit.kind === "bool") return value >= 1 ? "done" : "skipped";
  const n = Number.isInteger(value) ? value : value.toFixed(1);
  return habit.unit ? `${n} ${habit.unit}` : `${n}`;
}

function goalText(habit) {
  if (habit.kind === "bool") return "daily";
  const aim = habit.direction === "at_most" ? "≤" : "≥";
  return `goal ${aim} ${habit.goal}${habit.unit ? " " + habit.unit : ""}`;
}

// ---------- render ----------

function renderOverview(habits) {
  const overview = $("#overview");
  const empty = $("#empty-state");
  overview.hidden = habits.length === 0;
  empty.hidden = habits.length !== 0;
  if (!habits.length) return;

  const bestGoing = Math.max(0, ...habits.map((h) => h.streak.current));
  const totalMet = habits.reduce((s, h) => s + h.met_days, 0);
  const totalPossible = habits.length * WINDOW;
  $("#ov-habits").textContent = habits.length;
  $("#ov-streak").textContent = bestGoing;
  $("#ov-rate").textContent = totalPossible
    ? `${Math.round((totalMet / totalPossible) * 100)}%` : "0%";
}

function render(data) {
  WINDOW = data.window_days;
  renderOverview(data.habits);
  habitsEl.innerHTML = "";
  for (const habit of data.habits) habitsEl.appendChild(renderCard(habit));
}

function renderCard(habit) {
  const node = $("#habit-card").content.cloneNode(true);
  const card = $(".card", node);
  card.style.setProperty("--habit", `var(--slot-${habit.slot % 8})`);
  card.dataset.id = habit.id;

  $(".habit-name", node).textContent = habit.name;
  $(".habit-goal", node).textContent = goalText(habit);

  const cur = $(".streak-current", node);
  cur.textContent = habit.streak.current;
  cur.classList.toggle("zero", habit.streak.current === 0);
  $(".streak-best", node).textContent = habit.streak.best;
  $(".completion", node).textContent = `${Math.round(habit.completion * 100)}%`;

  if (habit.kind === "number") {
    $(".average", node).textContent = habit.average == null ? "—"
      : (Number.isInteger(habit.average) ? habit.average : habit.average.toFixed(1));
    $(".average-label", node).textContent = `avg${habit.unit ? " " + habit.unit : ""}`;
  } else {
    $(".average-metric", node).remove();
  }

  buildGrid($(".month-grid", node), $(".weekday-row", node), habit);
  if (habit.kind === "number") buildTrend($(".trend", node), habit);

  return node;
}

/* The month grid: trailing WINDOW days, laid out as weekday columns (Mon–Sun)
 * with leading blanks so real weekdays line up — the "calendar" read. */
function buildGrid(gridEl, weekdayEl, habit) {
  weekdayEl.innerHTML = WEEKDAYS.map((d) => `<span>${d[0]}</span>`).join("");

  const first = new Date();
  first.setDate(first.getDate() - (WINDOW - 1));
  const lead = (first.getDay() + 6) % 7;   // JS Sun=0 → Mon=0 offset
  for (let i = 0; i < lead; i++) {
    const pad = document.createElement("div");
    pad.className = "cell pad";
    gridEl.appendChild(pad);
  }

  for (const day of habit.series) {
    const d = new Date(day.date + "T00:00:00");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cell";
    btn.dataset.date = day.date;
    btn.innerHTML = `<span class="daynum">${d.getDate()}</span>`;
    if (day.date === todayISO()) btn.classList.add("today");
    if (day.value != null) btn.classList.add(day.met ? "met" : "missed");

    btn.addEventListener("mousemove", (e) => showTip(e,
      `${day.date} · ${fmtValue(habit, day.value)}`));
    btn.addEventListener("mouseleave", hideTip);
    btn.addEventListener("click", () => onCellClick(habit, day, btn));
    gridEl.appendChild(btn);
  }
}

/* Single-series trend for number habits: a line over the window with a dashed
 * goal line. One hue (the habit's), so no legend — the card title names it.
 * The chart stretches to the card width at a fixed height; strokes are
 * non-scaling so the line stays 2px crisp and the goal note lives in the
 * HTML caption (keeps text out of the stretched SVG). */
function buildTrend(trendEl, habit) {
  const pts = habit.series.filter((d) => d.value != null);
  if (pts.length < 2) return;
  trendEl.hidden = false;

  const W = 620, H = 130, pad = { t: 10, r: 6, b: 10, l: 6 };
  const values = habit.series.map((d) => d.value).filter((v) => v != null);
  const max = Math.max(habit.goal, ...values) * 1.1 || 1;
  const innerW = W - pad.l - pad.r, innerH = H - pad.t - pad.b;
  const x = (i) => pad.l + (innerW * i) / (habit.series.length - 1);
  const y = (v) => pad.t + innerH - (v / max) * innerH;

  // break the line at gaps so missing days don't draw a false straight segment
  const segments = [];
  let run = [];
  habit.series.forEach((d, i) => {
    if (d.value == null) { if (run.length) segments.push(run), run = []; }
    else run.push(`${x(i)},${y(d.value)}`);
  });
  if (run.length) segments.push(run);
  const lines = segments
    .map((s) => `<polyline class="series-line" points="${s.join(" ")}"/>`).join("");
  const gy = y(habit.goal);

  const aim = habit.direction === "at_most" ? "stay under" : "reach";
  trendEl.innerHTML = `
    <div class="trend-caption">Last ${WINDOW} days${habit.unit ? " · " + escapeAttr(habit.unit) : ""}
      — dashed line: ${aim} ${habit.goal}</div>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img"
         aria-label="Trend of ${escapeAttr(habit.name)} over ${WINDOW} days">
      <line class="baseline" x1="${pad.l}" y1="${pad.t + innerH}" x2="${W - pad.r}" y2="${pad.t + innerH}" vector-effect="non-scaling-stroke"/>
      <line class="goal-line" x1="${pad.l}" y1="${gy}" x2="${W - pad.r}" y2="${gy}" vector-effect="non-scaling-stroke"/>
      ${lines}
    </svg>`;
  trendEl.querySelectorAll(".series-line").forEach(
    (p) => p.setAttribute("vector-effect", "non-scaling-stroke"));
}

// ---------- logging ----------

async function onCellClick(habit, day, btn) {
  if (day.date > todayISO()) return;                 // no logging the future
  if (editingCell) { editingCell.remove(); editingCell = null; }

  if (habit.kind === "bool") {
    // cycle: empty → done → skipped → empty
    const next = day.value == null ? 1 : (day.value >= 1 ? 0 : null);
    await saveEntry(habit.id, day.date, next);
    return;
  }

  // number habit: inline input seeded with the current value
  const editor = document.createElement("input");
  editor.type = "text";
  editor.inputMode = "decimal";
  editor.className = "cell-input";
  editor.value = day.value ?? "";
  editor.setAttribute("aria-label", `${habit.name} for ${day.date}`);
  btn.replaceWith(editor);
  editingCell = editor;
  editor.focus();
  editor.select();

  const commit = async (save) => {
    editingCell = null;
    if (save) {
      const raw = editor.value.trim();
      await saveEntry(habit.id, day.date, raw === "" ? null : raw);
    } else {
      refresh();
    }
  };
  editor.addEventListener("keydown", (e) => {
    if (e.key === "Enter") commit(true);
    if (e.key === "Escape") commit(false);
  });
  editor.addEventListener("blur", () => commit(true));
}

async function saveEntry(habitId, date, value) {
  try {
    await api(`/api/habits/${habitId}/entries/${date}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    });
    await refresh();
  } catch (err) {
    setMsg(err.message, "err");
    refresh();
  }
}

// ---------- composer ----------

$("#kind").addEventListener("change", (e) => {
  $("#number-fields").hidden = e.target.value !== "number";
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(form);
  const id = fd.get("id");
  const payload = {
    name: fd.get("name"),
    kind: fd.get("kind"),
    goal: fd.get("goal"),
    unit: fd.get("unit"),
    direction: fd.get("direction"),
  };
  try {
    if (id) {
      await api(`/api/habits/${id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      await api("/api/habits", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    resetForm();
    setMsg(id ? "Saved." : "Added.", "ok");
    await refresh();
  } catch (err) {
    setMsg(err.message, "err");
  }
});

$("#cancel-edit").addEventListener("click", resetForm);

$("#demo-btn").addEventListener("click", async () => {
  try {
    await api("/api/seed-demo", { method: "POST" });
    await refresh();
  } catch (err) {
    setMsg(err.message, "err");
  }
});

habitsEl.addEventListener("click", async (e) => {
  const card = e.target.closest(".card");
  if (!card) return;
  const id = Number(card.dataset.id);
  if (e.target.closest(".delete")) {
    if (!confirm("Delete this habit and all its history?")) return;
    await api(`/api/habits/${id}`, { method: "DELETE" });
    await refresh();
  } else if (e.target.closest(".edit")) {
    startEdit(id);
  }
});

let CURRENT = [];

function startEdit(id) {
  const habit = CURRENT.find((h) => h.id === id);
  if (!habit) return;
  form.id.value = habit.id;
  form.name.value = habit.name;
  form.kind.value = habit.kind;
  form.kind.disabled = true;                 // kind is fixed once created
  form.goal.value = habit.goal;
  form.unit.value = habit.unit;
  form.direction.value = habit.direction;
  $("#number-fields").hidden = habit.kind !== "number";
  $("#composer-title").textContent = "Edit habit";
  $("#submit-btn").textContent = "Save changes";
  $("#cancel-edit").hidden = false;
  form.name.focus();
  form.scrollIntoView({ behavior: "smooth", block: "center" });
}

function resetForm() {
  form.reset();
  form.id.value = "";
  form.kind.disabled = false;
  $("#number-fields").hidden = true;
  $("#composer-title").textContent = "Add a habit";
  $("#submit-btn").textContent = "Add habit";
  $("#cancel-edit").hidden = true;
}

// ---------- misc ----------

function setMsg(text, kind) {
  const el = $("#form-msg");
  el.textContent = text;
  el.className = kind;
  if (kind === "ok") setTimeout(() => { el.textContent = ""; }, 4000);
}

function showTip(e, text) {
  tooltip.textContent = text;
  tooltip.style.left = `${e.clientX + 12}px`;
  tooltip.style.top = `${e.clientY - 30}px`;
  tooltip.hidden = false;
}
const hideTip = () => { tooltip.hidden = true; };

function escapeAttr(t) {
  return String(t ?? "").replaceAll("&", "&amp;").replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

async function refresh() {
  const data = await api("/api/dashboard");
  CURRENT = data.habits;
  render(data);
}

refresh().catch((err) => setMsg(err.message, "err"));
