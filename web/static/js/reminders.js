// In-app reminders. The server decides what is due; this file shows it once.
import { get, post } from "./api.js";
import { h, badge, button, dialog, toast } from "./ui.js";
import { openAssignment, openSession } from "./editors.js";
import { openStart } from "./focus.js";

let current = [];
const alerted = new Set(); // stops two checks at the same moment alerting twice

export async function checkReminders() {
  try { current = await get("/reminders"); } catch { return; }      // offline: keep the last list
  const bell = document.getElementById("bell");
  bell.textContent = current.length ? `Reminders (${current.length})` : "Reminders";
  bell.classList.toggle("has", current.length > 0);
  const fresh = current.filter((r) => !r.seen && !alerted.has(r.key));
  if (!fresh.length) return;
  fresh.forEach((r) => alerted.add(r.key));
  try {
    if (localStorage.getItem("semesterly-alerts") === "yes" && Notification.permission === "granted") {
      const notice = new Notification("Semesterly", {body: "Open your planner to review new reminders.", tag: "semesterly"});
      notice.onclick = () => { window.focus(); openReminders(); notice.close(); };
    }
  } catch { /* In-app reminders still work without desktop notification support. */ }
  if (fresh.length > 2) toast(`You have ${fresh.length} new reminders`, { action: "Show", onaction: openReminders });
  else for (const r of fresh) toast(`${r.missed ? "While you were away: " : ""}${r.title}. ${r.message}`, { action: "Open", onaction: openReminders });
  await post("/reminders/seen", { keys: fresh.map((r) => r.key) }).catch(() => {});
}

export function startReminders() {
  checkReminders();
  setInterval(checkReminders, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) checkReminders(); });
}

export async function openReminders() {
  const body = h("div");
  const box = dialog("Reminders", body);
  const leave = (open) => () => { box.close(); return open(); };
  async function draw() {
    await checkReminders();
    body.replaceChildren(current.length ? h("ul", { class: "list" }, current.map((r) => h("li", { class: "reminder" }, h("div", { class: "grow stack" },
      h("p", {}, h("strong", {}, r.title), " ", badge(r.kind === "deadline" ? "Deadline" : "Planned work", r.kind === "deadline" ? "bad" : "good"), " ", r.missed && badge("Missed", "warn")),
      h("p", {}, r.message), h("p", { class: "small muted" }, `Reminder from ${r.when_label}`), r.note && h("p", { class: "small" }, r.note),
      h("div", { class: "row" },
        !r.work_done && button("Start work", leave(() => openStart(r)), { class: "small primary" }),
        button("Open", leave(() => openAssignment(r.assignment_id)), { class: "small" }),
        r.session_id && button("Move", leave(() => openSession({ id: r.session_id, assignment_id: r.assignment_id, step_id: r.step_id, label: r.message.toLowerCase().replace("planned for ", "") })), { class: "small" }),
        button(r.kind === "deadline" ? "Remind me in an hour" : "Dismiss", async () => { await post("/reminders/hide", { key: r.key, minutes: 60 }); await draw(); }, { class: "small quiet" }))))))
      : h("p", { class: "muted" }, "Nothing needs your attention. Deadline reminders come back until you mark the work submitted."));
  }
  await draw();
}
