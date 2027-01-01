// Today: what is due, what fits in the time you have, and where to start.
import { get, post, put } from "../api.js";
import { sayLongDay, sayTime, sayMinutes, sayDay, today, sayDate } from "../dates.js";
import { h, badge, button, empty, stripe } from "../ui.js";
import { refresh, saved } from "../app.js";
import { openAssignment, openItem, openNewAssignment, openNewSubject, openDue } from "../editors.js";
import { openStart, plant } from "../focus.js";
import { suggestion } from "../suggestion.js";

export async function render(main) {
  const [t, subjects] = await Promise.all([get("/today"), get("/subjects")]);
  main.append(h("div", { class: "page-head today-heading" }, h("div", {},
    h("p", { class: "heading-label" }, "Your study dashboard"),
    h("h1", {}, "Today"), h("p", { class: "heading-date" }, `${sayLongDay(t.date)}, ${sayTime(t.time)}`)),
    h("div", { class: "heading-art", "aria-hidden": "true" }, h("span"), h("span"), h("span"))));

  for (const hday of t.holidays) main.append(h("div", { class: "notice good row apart" },
    h("span", {}, h("strong", {}, hday.title), hday.end_date === t.date ? " · No classes today" : ` · No classes through ${sayDate(hday.end_date)}`),
    button("Edit", () => openItem(hday), { class: "small", "aria-label": `Edit ${hday.title}` })));
  if (!subjects.length) {
    main.append(empty("Start with your timetable", "Add your classes once, then add what is due. Semesterly finds the free time in between and helps you decide what to do first.",
      h("a", { class: "btn primary", href: "#/import" }, "Import timetable"), button("Add a subject", openNewSubject), button("Add an assignment", () => openNewAssignment()),
      button("Load sample subjects", async () => saved("Loaded sample subjects. They are invented and marked Sample.", await post("/sample")))));
    return;
  }

  const left = h("div", { class: "stack-lg" }), right = h("aside", { class: "stack-lg", "aria-label": "Your day" });
  main.append(h("div", { class: "today" }, left, right));
  if (t.free_now) left.append(freeNow(t.free_now));
  if (t.replan.length) left.append(replan(t.replan));
  left.append(actions(t));
  right.append(nextClass(t.next_class, t.classes_resume), schedule(t.schedule), deadlines(t.deadlines, t.exams), shelf(t.grown));
}

function freeNow(free) {
  return h("section", { class: "free" },
    h("h2", {}, `You are free for ${sayMinutes(free.minutes)}`), h("p", {}, `Until ${sayTime(free.until)}, then ${free.then}.`),
    free.fits.length ? h("div", { class: "stack" }, h("p", {}, "You could finish one of these:"), h("div", { class: "row" }, free.fits.map((f) =>
      button(`${f.title}, about ${sayMinutes(f.minutes)}`, () => openStart(f), { class: "small" })))) : h("p", { class: "muted" }, "Nothing on your list is short enough for this gap. Add smaller steps to an assignment to use it."));
}

function replan(sessions) {
  return h("section", { class: "card" }, h("h2", {}, "Needs a new time"), h("ul", { class: "list" }, sessions.map((s) => h("li", {}, h("div", { class: "grow stack" },
    h("p", {}, h("button", { class: "link", type: "button", onclick: () => openAssignment(s.assignment_id) }, s.title), " ", s.unfinished ? badge("Unfinished", "warn") : badge("Conflict", "bad")),
    h("p", { class: "small" }, s.unfinished ? `The session on ${s.label} ended and the work is not marked complete.` : `Planned for ${s.label}. ${s.problems.join(". ")}.`),
    suggestion({ assignment_id: s.assignment_id, step_id: s.step_id, session_id: s.id, minutes: s.minutes, current: s }, { title: "Suggested time" }))))));
}

function actions(t) {
  if (!t.actions.length) {
    return empty("Nothing left to do", "Add your next assignment and it will show up here in order of urgency.", button("Add assignment", () => openNewAssignment(), { class: "primary" }));
  }
  const ids = t.actions.map((a) => a.assignment_id);
  const move = (from, by) => async () => {
    const order = [...ids];
    order.splice(from + by, 0, order.splice(from, 1)[0]);
    await put("/today/order", { ids: order });
    await refresh();
  };
  const row = (a, n) => h("li", { class: n ? "" : "first" }, stripe(a.color), h("div", { class: "grow stack" },
    h("p", {}, h("button", { class: `link${n ? "" : " marked"}`, type: "button", onclick: () => openAssignment(a.assignment_id) }, a.title), " ",
      a.overdue && badge("Overdue", "bad"), " ", a.short_of_time && badge("Not enough time planned", "warn"), " ", a.work_done && badge("Awaiting submission", "warn")),
    h("p", { class: "small" }, a.reason), a.step_id && h("p", { class: "small muted" }, `Next step: ${a.next_title.replace(` (${a.title})`, "")}, ${sayMinutes(a.next_minutes)}`),
    h("div", { class: "row" },
      a.work_done ? button("Mark submitted", async () => saved(`${a.title} marked submitted. Its reminders are cleared.`, await post(`/assignments/${a.assignment_id}/submit`)), { class: n ? "small" : "primary" })
        : a.steps_done ? button("Mark work complete", async () => saved(`Work complete. ${a.title} still needs to be submitted.`, await post(`/assignments/${a.assignment_id}/complete-work`)), { class: n ? "small" : "primary" })
        : button("Start work", () => openStart({ assignment_id: a.assignment_id, step_id: a.step_id, title: a.next_title }), { class: n ? "small" : "primary" }),
      button("Change date", () => openDue(a.assignment_id), { class: "small quiet" }),
      n > 0 && button("Move up", move(n, -1), { class: "small quiet", "aria-label": `Move up: ${a.title}`, "data-keep": `up-${a.assignment_id}` }),
      n < ids.length - 1 && button("Move down", move(n, 1), { class: "small quiet", "aria-label": `Move down: ${a.title}`, "data-keep": `down-${a.assignment_id}` }))));
  const rest = t.actions.slice(5);
  return h("section", { class: "card" }, h("div", { class: "row apart" }, h("h2", {}, "What to do first"),
    t.own_order && button("Use suggested order", async () => { await put("/today/order", { ids: [] }); await refresh(); }, { class: "small quiet" })),
    h("ul", { class: "list actions" }, t.actions.slice(0, 5).map(row)),
    rest.length ? h("details", {}, h("summary", {}, `${rest.length} more`), h("ul", { class: "list actions" }, rest.map((a, n) => row(a, n + 5)))) : "");
}

function nextClass(c, resume) {
  if (resume) return h("section", { class: "card" }, h("h2", {}, "No classes today"),
    h("p", { class: "muted" }, `Classes start on ${sayLongDay(resume)}.`));
  return h("section", { class: "card" }, h("h2", {}, "Next class"), c ? h("div", { class: "row nowrap" }, stripe(c.subject?.color), h("div", {},
    h("p", {}, h("strong", {}, c.title)), h("p", { class: "small" }, `${c.date === today() ? "Today" : sayDay(c.date)}, ${sayTime(c.start)} to ${sayTime(c.end)}`), c.room && h("p", { class: "small muted" }, c.room)))
    : h("p", { class: "muted" }, "No classes in the next week."));
}

const WORD = { class: "Class", busy: "Personal", exam: "Exam", session: "Work" };
function schedule(items) {
  return h("section", { class: "card" }, h("h2", {}, "Today's plan"), items.length ? h("ul", { class: "list" }, items.map((i) => h("li", {},
    h("span", { class: "when num small" }, i.periods ? [h("time", {}, sayTime(i.start)), " – ", h("time", {}, sayTime(i.end))] : i.start ? sayTime(i.start) : "All day"), h("div", { class: "grow" },
      h("button", { class: "link", type: "button", onclick: () => openItem(i) }, i.title), " ", badge(i.done ? "Done" : WORD[i.kind], i.done ? "good" : `kind-${i.kind}`)))))
    : h("p", { class: "muted" }, "Nothing planned today."));
}

function deadlines(items, exams) {
  return h("section", { class: "card" }, h("h2", {}, "Due in the next 7 days"), items.length || exams.length ? h("ul", { class: "list" }, exams.map((e) => h("li", {}, stripe(e.subject.color), h("div", { class: "grow" },
    h("button", { class: "link", type: "button", onclick: () => openItem(e) }, e.title), " ", badge("Exam", "kind-exam"), h("p", { class: "small" }, `${sayDay(e.date)}${e.start ? `, ${sayTime(e.start)}` : ""}`)))), items.map((d) => h("li", {}, stripe(d.color), h("div", { class: "grow" },
    h("button", { class: "link", type: "button", onclick: () => openAssignment(d.assignment_id) }, d.title), h("p", { class: "small" }, d.due_label, " ", d.overdue && badge("Overdue", "bad")), h("p", { class: "small muted" }, d.status_label)))))
    : h("p", { class: "muted" }, "No deadlines or exams this week."));
}

function shelf(grown) {
  if (!grown.length) return "";
  const total = grown.reduce((sum, m) => sum + m, 0);
  return h("section", { class: "card" }, h("h2", {}, "Today's shelf"), h("div", { class: "shelf" }, grown.map((m) => plant(m / 25, 54))), h("p", { class: "small muted" }, `${sayMinutes(total)} focused today.`));
}
