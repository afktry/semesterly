// The focus timer. The server stores when it started and any pauses. This file
// only draws the time left, so a refresh or a sleeping tab cannot change it.
import { get, post, newId } from "./api.js";
import { h, button, dialog, toast } from "./ui.js";
import { saved } from "./app.js";
import { openSession } from "./editors.js";

let focus = null;   // the server's latest answer
let endsAt = 0;     // this device's clock when the timer reaches zero
let box = null;     // the open timer dialog
let ticker = null;

const pill = document.getElementById("focus-pill");
const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
const left = () => (!focus ? 0 : focus.state === "running" ? Math.max(0, Math.ceil((endsAt - Date.now()) / 1000)) : Math.max(0, focus.seconds_left));

function take(next) {
  focus = next;
  if (focus) endsAt = Date.now() + focus.seconds_left * 1000;
  clearInterval(ticker);
  if (focus?.state === "running") ticker = setInterval(tick, 500);
  tick();
}

async function tick() {
  const active = focus && focus.state !== "ended";
  pill.hidden = !active;
  if (!active) return;
  pill.textContent = focus.state === "expired" ? "Focus time is up" : `${focus.state === "paused" ? "Paused" : "Focus"} ${clock(left())}`;
  const time = box?.querySelector(".time");
  if (time) { time.textContent = clock(left()); box.querySelector(".plant").replaceWith(plant(1 - left() / (focus.planned_minutes * 60))); }
  if (focus.state === "running" && left() <= 0) { clearInterval(ticker); await syncFocus({ openIfFinished: true }); }
}

export async function syncFocus({ openIfFinished = false } = {}) {
  try { take((await get("/focus")).focus); } catch { return; }
  if (openIfFinished && focus?.state === "expired") openFocus();
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) syncFocus({ openIfFinished: true }); });

// Start Work: choose 25 or 45 minutes.
export function openStart({ assignment_id, step_id, title }) {
  if (focus && focus.state !== "ended") { toast("A focus session is already open. Finish or end it first."); openFocus(); return; }
  const id = newId();
  const start = (minutes) => button(`${minutes} minutes`, async () => {
    const result = await post("/focus", { id, assignment_id, step_id: step_id || null, minutes });
    chooser.close();
    take(result.focus);
    openFocus();
    await saved(`Started ${result.focus.title}`);
  }, { class: "primary big" });
  const chooser = dialog("Start work", h("p", {}, h("strong", {}, title)), h("p", {}, "How long do you want to focus?"), h("div", { class: "row" }, start(25), start(45)),
    h("p", { class: "hint" }, "The timer never marks work as finished. That is always your call."));
}

export function openFocus() {
  if (!focus) return;
  if (box?.isConnected) { draw(); return; }   // already open
  box = dialog("Focus session", h("div", { class: "focus" }));
  draw();
}

function draw() {
  const f = focus;
  const over = f.state === "expired" || f.state === "ended";
  const minutes = Math.floor(f.elapsed_seconds / 60);
  const control = (action) => async () => { take((await post(`/focus/${f.id}/${action}`)).focus); draw(); };
  // Ending twice is harmless, and the server ignores a session that already ended.
  const end = async () => take((await post(`/focus/${f.id}/end`)).focus);
  const more = async () => {
    await end();
    box.close();
    openSession({ assignment_id: f.assignment_id, step_id: f.step_id });
  };
  box.querySelector(".focus").replaceChildren(
    h("p", { class: "focus-title" }, h("strong", {}, f.title)), f.step_id ? h("p", { class: "muted" }, f.assignment_title) : "",
    plant(over ? minutes / f.planned_minutes : 1 - left() / (f.planned_minutes * 60)),
    over ? h("p", { class: "focus-done" }, minutes ? `${minutes} ${minutes === 1 ? "minute" : "minutes"} focused. Your plant is on today's shelf.` : "Session ended.") : h("p", { class: "time num", role: "timer", "aria-label": "Time left" }, clock(left())),
    f.work_done ? h("p", { class: "notice good" }, f.step_id ? "This step is complete." : "Work complete. The deadline reminder stays on until you mark the assignment submitted.")
      : over ? h("p", {}, "The timer ending does not finish the work. What next?") : "",
    h("div", { class: "row center" },
      !f.work_done && button("Mark work complete", async () => {
        const result = await post(`/focus/${f.id}/complete-work`);
        take(result.focus);
        draw();
        await saved(f.step_id ? `Finished step: ${f.title}` : `Work complete. ${f.title} still needs to be submitted.`, result);
      }, { class: "primary" }),
      f.state === "running" && button("Pause", control("pause")),
      f.state === "paused" && button("Resume", control("resume")),
      over && !f.work_done && button("Schedule more time", more),
      !over && button("End session", async () => { await control("end")(); await saved("Focus session ended"); }),
      over && button("Done for now", async () => { await end(); box.close(); await saved("Focus session saved"); })));
}

// An original little plant that grows from a seed as the minutes pass.
export function plant(progress, size = 120) {
  const p = Math.max(0, Math.min(1, progress || 0));
  const top = 74 - 46 * p;
  const leaf = (at, side) => p > at && h("path", { d: `M50 ${74 - 46 * at} q${side * 9} -13 ${side * 21} -9 q${side * -5} 13 ${side * -21} 9z`, fill: side > 0 ? "#2f8f6f" : "#0f6b5c" });
  return h("svg", { class: "plant", viewBox: "0 0 100 100", width: size, height: size, "aria-hidden": "true" },
    h("path", { d: `M50 76 V${top}`, stroke: "#0f6b5c", "stroke-width": 3, "stroke-linecap": "round" }),
    leaf(0.2, 1), leaf(0.4, -1), leaf(0.6, 1), leaf(0.8, -1),
    p >= 1 ? h("g", { fill: "#ffd24a" }, [[0, -7], [7, -1], [4, 7], [-4, 7], [-7, -1]].map(([x, y]) => h("circle", { cx: 50 + x, cy: top + y, r: 5 })), h("circle", { cx: 50, cy: top + 1, r: 4, fill: "#b4561f" })) : h("circle", { cx: 50, cy: top, r: 2.5, fill: "#2f8f6f" }),
    h("path", { d: "M34 74 H66 L62 94 H38 Z", fill: "#b4561f" }), h("rect", { x: 31, y: 71, width: 38, height: 7, rx: 2, fill: "#8f4115" }));
}
