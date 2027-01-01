// Week, month and agenda. All three draw the same items from the server.
import { get, patch } from "../api.js";
import { addDays, addMonths, dayNumber, DAYS, firstOfMonth, monday, nowTime, sayDay, sayLongDay, sayMonth, sayTime, today, toMinutes, toTime } from "../dates.js";
import { calendarLimit, firstCalendarDate } from "../dates.js";
import { h, badge, button, input, toast, confirm } from "../ui.js";
import { refresh, saved } from "../app.js";
import { openAddOn, openBusy, openClass, openExam, openItem, openHoliday } from "../editors.js";

const WORD = { class: "Class", busy: "Personal", exam: "Exam", session: "Work", deadline: "Due", holiday: "No classes" };
const inRange = (d) => d >= firstCalendarDate && d <= calendarLimit();
const bound = (d) => d < firstCalendarDate ? firstCalendarDate : d > calendarLimit() ? calendarLimit() : d;

function jump(view, date) {
  const picker = input("jump", { type: "date", required: true, value: date, min: firstCalendarDate, max: calendarLimit(),
    "aria-label": "Go to date", "data-keep": "jump" });
  return h("form", { class: "row date-jump", onsubmit: (event) => {
    event.preventDefault();
    if (picker.reportValidity()) show(view, picker.value);
  } }, h("label", {}, "Go to date", picker), h("button", { type: "submit", class: "btn small" }, "Go"));
}
const SCALE = 1.05; // pixels per minute in the week grid

// The view and date live in the address, so Back and refresh keep your place.
function show(view, date) {
  history.replaceState(null, "", `#/calendar?view=${view}&date=${date}`);
  return refresh();
}

export async function render(main, { query }) {
  const requested = query.get("date") || "";
  const value = new Date(`${requested}T00:00:00Z`);
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(requested) && Number.isFinite(value.getTime()) && value.toISOString().startsWith(requested);
  const date = valid ? bound(requested) : today();
  const view = ["week", "month", "agenda"].includes(query.get("view")) ? query.get("view") : window.innerWidth < 760 ? "agenda" : "week";
  const month = view === "month";
  const start = monday(month ? firstOfMonth(date) : date);
  const end = month ? addDays(monday(addDays(addMonths(firstOfMonth(date), 1), -1)), 6) : addDays(start, 6);
  if (requested && requested !== date) history.replaceState(null, "", `#/calendar?view=${view}&date=${date}`);
  const items = await get(`/calendar?start=${bound(start)}&end=${bound(end)}`);
  const step = (by) => show(view, bound(month ? addMonths(date, by) : addDays(date, by * 7)));
  const atEnd = month ? firstOfMonth(date) === firstOfMonth(calendarLimit()) : end >= calendarLimit();
  const atStart = month ? firstOfMonth(date) === firstOfMonth(firstCalendarDate) : start <= firstCalendarDate;

  main.dataset.start = bound(start);
  main.dataset.end = bound(end);
  main.append(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, month ? sayMonth(date) : `${sayDay(bound(start))} to ${sayDay(bound(end))}`), h("p", { class: "muted" }, `Selected: ${sayLongDay(date)}`)),
      h("div", { class: "row" },
        button("Previous", () => step(-1), { disabled: atStart, "data-keep": "prev", "aria-label": `Previous ${month ? "month" : "week"}` }), button("Today", () => show(view, today()), { "data-keep": "today" }),
        button("Next", () => step(1), { disabled: atEnd, "data-keep": "next", "aria-label": `Next ${month ? "month" : "week"}` }),
        h("div", { class: "tabs", role: "group", "aria-label": "Calendar view" }, ["week", "month", "agenda"].map((v) =>
          button(v[0].toUpperCase() + v.slice(1), () => show(v, date), { "aria-pressed": String(v === view), "data-keep": `view-${v}` }))))),
    h("div", { class: "row apart calendar-tools" }, jump(view, date),
      h("div", { class: "row" }, h("span", { class: "muted" }, "Add:"), button("Class", () => openClass({ date }), { class: "small" }), button("Personal block", () => openBusy({ date }), { class: "small" }), button("Exam", () => openExam({ date }), { class: "small" }),
        button("Holiday or break", () => openHoliday(date), { class: "small break-action" }))),
    month ? monthGrid(start, end, date, items) : view === "week" ? weekGrid(start, date, items) : agenda(start, 7, items));
  if (month) main.append(h("section", { class: "card" }, h("div", { class: "row apart" }, h("h2", {}, sayLongDay(date)), button("Open this week", () => show("week", date), { class: "small" })), dayList(date, items)));
}

const on = (date, items) => items.filter((i) => i.date === date);
const subjectColor = (i) => (i.subject ? { "--subject": i.subject.color } : {});
const state = (i) => (i.kind === "deadline" ? (i.done ? "Submitted" : "") : i.done ? "Done" : i.problems?.length ? "Conflict" : i.unfinished ? "Unfinished" : i.changed ? "Changed this week" : "");

// Read aloud after the text that is visible in the grid.
const more = (i) => h("span", { class: "sr" }, `, ${[i.end && !i.periods && `until ${sayTime(i.end)}`, sayDay(i.date), ...(i.problems || [])].filter(Boolean).join(", ")}`);

// What a screen reader says for one item in the agenda.
function describe(i) {
  const time = i.kind === "deadline" ? (i.start ? `due ${sayTime(i.start)}` : "due date only") : i.start ? `${sayTime(i.start)} to ${sayTime(i.end)}` : "no time given";
  return [WORD[i.kind], i.title, sayDay(i.date), time, state(i), ...(i.problems || [])].filter(Boolean).join(", ");
}
const classes = (i) => `item ${i.kind}${i.done ? " done" : ""}${i.problems?.length ? " conflict" : ""}`;

function chip(i) {
  return h("button", { type: "button", class: classes(i), style: subjectColor(i), onclick: () => openItem(i) },
    h("span", { class: "kind" }, i.kind === "deadline" ? (i.done ? "Submitted" : i.start ? `Due ${sayTime(i.start)}` : "Due, date only") : WORD[i.kind]), " ", h("span", { class: "name" }, i.title), more(i));
}

// ---------- week ----------

// Put overlapping items side by side: each takes the first free lane.
function lanes(items) {
  const placed = items.map((i) => {
    const at = toMinutes(i.start);
    // A deadline is drawn as the half hour that ends at the due time.
    const from = i.kind === "deadline" ? Math.max(0, at - 30) : at;
    return { i, from, to: i.kind === "deadline" ? from + 30 : i.end > i.start ? toMinutes(i.end) : 1440 };
  }).sort((a, b) => a.from - b.from || b.to - a.to);
  let group = [], groupEnd = -1;
  const finish = () => { const count = Math.max(0, ...group.map((p) => p.lane + 1)); group.forEach((p) => { p.count = count; }); };
  for (const p of placed) {
    if (p.from >= groupEnd) { finish(); group = []; }
    const taken = group.filter((q) => q.to > p.from).map((q) => q.lane);
    p.lane = 0;
    while (taken.includes(p.lane)) p.lane++;
    group.push(p);
    groupEnd = Math.max(...group.map((q) => q.to));
  }
  finish();
  return placed;
}

function weekGrid(start, selected, items) {
  const days = DAYS.map((_, n) => addDays(start, n));
  const columns = days.map((d) => lanes(on(d, items).filter((i) => i.start)));
  const all = columns.flat();
  const first = Math.min(8 * 60, ...all.map((p) => Math.floor(p.from / 60) * 60));
  const last = Math.max(20 * 60, ...all.map((p) => Math.ceil(p.to / 60) * 60));
  const hours = Array.from({ length: (last - first) / 60 }, (_, n) => first + n * 60);
  const height = { height: `${(last - first) * SCALE}px`, "--hour": `${60 * SCALE}px` };

  let moving;
  async function drop(event, date) {
    event.preventDefault();
    if (!moving || !inRange(date)) return;
    const { session, offset } = moving;
    moving = null;
    const y = event.clientY - event.currentTarget.getBoundingClientRect().top - offset;
    const minute = first + Math.round(y / SCALE / 5) * 5;
    if (minute < 0 || minute + session.minutes > 1440) {
      toast("Choose a time within one day.", { error: true });
      return;
    }
    const time = toTime(minute);
    if (!await confirm("Move work session?", session.title + " on " + sayLongDay(date) + " at " + sayTime(time) + ". The deadline stays fixed.", "Move session")) return;
    try {
      const result = await patch("/sessions/" + session.id, { date, time, minutes: session.minutes });
      await saved("Work session moved", result);
    } catch (error) { toast(error.problems?.join(" ") || error.message, { error: true }); }
  }
  const column = (d, n) => h("div", { class: `col${d === today() ? " is-today" : ""}`, style: height,
    ondragover: e => { if (moving && inRange(d)) e.preventDefault(); },
    ondrop: e => drop(e, d), onclick: (e) => {
    if (e.target !== e.currentTarget || !inRange(d)) return;
    const minute = first + Math.floor(e.offsetY / SCALE / 30) * 30;
    openAddOn(d, toTime(Math.max(0, Math.min(1410, minute))));
  } }, columns[n].map(({ i, from, to, lane, count }) => h("button", {
    type: "button", class: `${classes(i)}${to - from < 45 ? " short" : ""}`, onclick: () => openItem(i),
    draggable: i.kind === "session" && !i.done ? "true" : "false",
    ondragstart: e => {
      if (i.kind !== "session" || i.done) return e.preventDefault();
      moving = { session: i, offset: e.clientY - e.currentTarget.getBoundingClientRect().top };
      e.dataTransfer.setData("text/plain", "Work session");
      e.dataTransfer.effectAllowed = "move";
    },
    ondragend: () => { moving = null; },
    style: { ...subjectColor(i), top: `${(from - first) * SCALE}px`, height: `${Math.max(24, (to - from) * SCALE - 2)}px`, left: `${(lane / count) * 100}%`, width: `calc(${100 / count}% - 3px)` },
  }, h("span", { class: i.periods ? "kind num lab-range" : "kind num" }, i.periods ? [h("time", {}, sayTime(i.start)), " – ", h("time", {}, sayTime(i.end))]
    : i.kind === "deadline" ? (i.done ? "Submitted" : `Due ${sayTime(i.start).replace(":00", "")}`) : `${state(i) || WORD[i.kind]}, ${sayTime(i.start)}`), " ", h("span", { class: "name" }, i.title), " ",
  i.periods && i.changed && h("span", { class: "small" }, state(i)),
  i.room && h("span", { class: "room" }, i.room), more(i))),
  d === today() && toMinutes(nowTime()) >= first && toMinutes(nowTime()) <= last && h("div", { class: "now", style: { top: `${(toMinutes(nowTime()) - first) * SCALE}px` } }, h("span", {}, "Now")));

  const box = h("div", { class: "week-scroll", tabindex: "0", role: "region", "aria-label": "Week calendar" }, h("div", { class: "week" },
    h("div", { class: "corner" }), days.map((d, n) => h("div", { class: `day-head${d === today() ? " is-today" : ""}${d === selected ? " selected" : ""}` },
      h("button", { type: "button", disabled: !inRange(d), "data-keep": `day-${d}`, title: "Add something on this day", onclick: () => openAddOn(d, "17:00") }, h("span", {}, DAYS[n].slice(0, 3)), " ", h("strong", {}, dayNumber(d)), h("span", { class: "sr" }, `, ${sayMonth(d)}, add something`)))),
    h("div", { class: "corner small muted" }, "All day"), days.map((d) => h("div", { class: "all-day" }, on(d, items).filter((i) => !i.start).map(chip))),
    h("div", { class: "hours num", style: height }, hours.map((m) => h("span", { style: { top: `${(m - first) * SCALE}px` } }, sayTime(toTime(m)).replace(":00", "")))), days.map(column)));
  // On a narrow screen, start at the selected day instead of Monday.
  requestAnimationFrame(() => { box.scrollLeft = days.indexOf(selected) * box.querySelector(".day-head").offsetWidth; });
  return box;
}

// ---------- month ----------

function monthGrid(start, end, selected, items) {
  const days = [];
  for (let d = start; d <= end; d = addDays(d, 1)) days.push(d);
  return h("div", { class: "month" }, DAYS.map((d) => h("div", { class: "month-head" }, d.slice(0, 3))), days.map((d) => {
    if (!inRange(d)) return h("div", { class: "cell outside", "aria-hidden": "true" });
    const here = on(d, items), key = here.filter((i) => i.kind === "deadline" || i.kind === "exam");
    const breaks = here.filter((i) => i.kind === "holiday");
    const due = key.filter((i) => !i.done).length, count = (kind) => here.filter((i) => i.kind === kind).length;
    const rest = [[count("class"), "class", "classes"], [count("session"), "work session", "work sessions"]].filter(([n]) => n).map(([n, one, many]) => `${n} ${n === 1 ? one : many}`);
    return h("div", { class: `cell${d.slice(0, 7) !== selected.slice(0, 7) ? " outside" : ""}${d === today() ? " is-today" : ""}${d === selected ? " selected" : ""}${due > 2 ? " cluster" : ""}` },
      h("button", { type: "button", class: "date", "data-keep": `date-${d}`, "aria-pressed": String(d === selected), "aria-label": [sayLongDay(d), due ? `${due} deadlines or exams` : "nothing due", ...breaks.map((i) => i.title)].join(", "), onclick: () => show("month", d) }, dayNumber(d)),
      breaks.map((i) => h("button", { type: "button", class: "month-break", "aria-label": `Edit ${i.title}, ${sayDay(d)}`, onclick: () => openItem(i) },
        h("span", {}, i.title), h("span", {}, "Off"))),
      due > 0 && h("span", { class: "due-count" }, `${due} due`), h("div", { class: "chips" }, key.slice(0, 3).map(chip), key.length > 3 && h("span", { class: "small" }, `and ${key.length - 3} more`)), h("p", { class: "rest" }, rest.join(", ")));
  }));
}

// ---------- agenda ----------

function dayList(date, items) {
  const here = on(date, items);
  return h("div", { class: "stack" }, here.length ? h("ul", { class: "list agenda" }, here.map((i) => h("li", {}, h("span", { class: "when num small" }, i.start ? sayTime(i.start) : i.kind === "deadline" ? "Date only" : "All day"),
    h("span", { class: "stripe", style: subjectColor(i) }), h("div", { class: "grow" }, h("button", { class: "link", type: "button", "aria-label": describe(i), onclick: () => openItem(i) }, i.title), " ", badge(WORD[i.kind], `kind-${i.kind}`), " ", state(i) && badge(state(i), i.done ? "good" : i.changed ? "" : "warn"),
      h("p", { class: "small muted" }, [i.end && i.kind !== "deadline" ? `Until ${sayTime(i.end)}` : "", i.room].filter(Boolean).join(", ")), (i.problems || []).map((p) => h("p", { class: "error" }, p)))))) : h("p", { class: "muted" }, "Nothing planned."),
  h("div", {}, button("Add", () => openAddOn(date, "17:00"), { class: "small", "aria-label": `Add on ${sayLongDay(date)}` })));
}

const agenda = (start, count, items) => h("div", { class: "stack-lg" }, Array.from({ length: count }, (_, n) => addDays(start, n)).filter(inRange).map((d) =>
  h("section", { class: `card${d === today() ? " is-today" : ""}` }, h("h2", {}, sayLongDay(d), d === today() ? " (today)" : ""), dayList(d, items))));
