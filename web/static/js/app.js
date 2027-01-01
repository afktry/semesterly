// Starts the app, switches between screens and refreshes them after a change.
import { get, post, ApiError } from "./api.js";
import { setClock, today, nowTime, sayLongDay, sayTime } from "./dates.js";
import { h, button, closeDialogs, toast } from "./ui.js";
import { openNewAssignment } from "./editors.js";
import { startReminders, checkReminders, openReminders } from "./reminders.js";
import { syncFocus, openFocus } from "./focus.js";

// Each screen is a file with a render(main, params) function.
const SCREENS = {
  today: ["Today", () => import("./views/today.js")],
  calendar: ["Calendar", () => import("./views/calendar.js")],
  assignments: ["Assignments", () => import("./views/assignments.js")],
  subjects: ["Subjects", () => import("./views/subjects.js")],
  settings: ["Settings", () => import("./views/settings.js")],
  tools: [null, () => import("./views/tools.js")],
  import: [null, () => import("./views/import.js")],     // reached from Today and Subjects
};

const main = document.getElementById("main");
let latest = 0;
let clockSettings;

function loadClockSettings() {
  clockSettings ??= get("/settings").catch((error) => {
    clockSettings = undefined;
    throw error;
  });
  return clockSettings;
}

// "#/subjects/abc?tab=files" -> { screen: "subjects", id: "abc", query }
export function where() {
  const [path, query = ""] = location.hash.slice(2).split("?");
  const [screen, id] = path.split("/");
  return { screen: SCREENS[screen] ? screen : "today", id: id && decodeURIComponent(id), query: new URLSearchParams(query) };
}
export const go = (hash) => { if (location.hash === hash) refresh(); else location.hash = hash; };

// Draw the current screen again from the server's data.
export async function refresh({ focus = false } = {}) {
  const ticket = ++latest;
  const { screen, id, query } = where();
  const scroll = window.scrollY;
  document.querySelectorAll("#nav a").forEach((a) => {
    const current = a.dataset.screen === (screen === "import" ? "subjects" : screen);
    if (current) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  const page = h("div", { class: `page page-${screen}` });
  if (focus) {
    main.replaceChildren(h("div", { class: "page", role: "status", "aria-live": "polite" },
      h("h1", {}, SCREENS[screen][0] || (screen === "tools" ? "Student tools" : "Import timetable")),
      h("p", { class: "muted" }, "Loading")));
    window.scrollTo(0, 0);
  }
  try {
    const [settings, view] = await Promise.all([loadClockSettings(), SCREENS[screen][1]()]);
    setClock(settings);
    await view.render(page, { id, query });
  } catch (error) {
    if (!(error instanceof ApiError)) console.error(error);
    page.replaceChildren(h("div", { class: "empty" }, h("h1", {}, "This page could not load"),
      h("p", {}, error instanceof ApiError ? error.message : "Something went wrong while drawing this page."), button("Try again", () => refresh())));
  }
  if (ticket !== latest) return;            // a newer screen was asked for meanwhile
  const keep = main.contains(document.activeElement) && document.activeElement.dataset.keep;
  main.replaceChildren(page);
  if (keep) main.querySelector(`[data-keep="${CSS.escape(keep)}"]`)?.focus({ preventScroll: true });
  document.title = `${SCREENS[screen][0] || (screen === "tools" ? "Student tools" : "Import timetable")} - Semesterly`;
  if (focus) { window.scrollTo(0, 0); main.focus({ preventScroll: true }); } else window.scrollTo(0, scroll);
  main.dataset.ready = String(ticket);      // lets the browser tests know drawing has finished
}

// Call after every successful save: message, Undo button, redraw.
// `result` is the server's reply and `result.change` is what Undo needs.
export async function saved(message, result = {}, { action, onaction } = {}) {
  clockSettings = undefined;
  const change = result.change;
  if (change) toast(message, { action: "Undo", onaction: () => undo(change.id) });
  else toast(message);
  if (action) toast(action.text, { action: action.label, onaction });
  for (const s of (result.conflicts || []).slice(0, 2)) toast(`${s.title} now has a conflict. It is on Today with a suggested time.`, { action: "Open Today", onaction: () => { closeDialogs(); go("#/today"); } });
  await Promise.all([refresh(), checkReminders(), syncFocus()]);
}

export async function undo(changeId) {
  try {
    const { label } = await post(`/changes/${changeId}/undo`);
    closeDialogs();
    toast(`Undone: ${label}`);
    await Promise.all([refresh(), checkReminders(), syncFocus()]);
  } catch (error) { toast(error.message, { error: true }); }
}

document.getElementById("nav").append(...Object.entries(SCREENS).filter(([, [name]]) => name)
  .map(([key, [name]]) => h("a", { href: `#/${key}`, "data-screen": key }, name)));
document.getElementById("add").addEventListener("click", () => openNewAssignment());
document.getElementById("bell").addEventListener("click", () => openReminders());
document.getElementById("focus-pill").addEventListener("click", () => openFocus());
document.querySelector(".skip").addEventListener("click", (e) => { e.preventDefault(); main.focus(); });
window.addEventListener("hashchange", () => { closeDialogs(); refresh({ focus: true }); });

// Today and Calendar depend on the time, so a tab left open must catch up by
// itself. Leave the page alone while the student is in the middle of something.
function catchUp() {
  const busy = document.hidden || document.querySelector("dialog[open]") || main.querySelector("details[open], .others:not([hidden])")
    || (main.contains(document.activeElement) && document.activeElement.matches("input, select, textarea"));
  if (!busy && ["today", "calendar"].includes(where().screen)) refresh();
}
// Update the displayed minute without redrawing the planner or interrupting edits.
function updateTodayClock() {
  const clock = document.getElementById("today-clock");
  if (!clock) return;
  const date = today();
  const label = `${sayLongDay(date)}, ${sayTime(nowTime())}`;
  if (clock.textContent !== label) clock.textContent = label;
  if (clock.dataset.date !== date) catchUp();
}
setInterval(updateTodayClock, 1000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) updateTodayClock();
});
document.addEventListener("visibilitychange", catchUp);
setInterval(catchUp, 5 * 60 * 1000);

// Not "await" here: the screens import this file, so it has to finish loading first.
refresh().then(() => syncFocus({ openIfFinished: true })).then(startReminders);
const preloadScreens = () => {
  for (const [, load] of Object.values(SCREENS)) load().catch(() => {});
};
if ("requestIdleCallback" in window) requestIdleCallback(preloadScreens, { timeout: 2000 });
else setTimeout(preloadScreens, 500);
