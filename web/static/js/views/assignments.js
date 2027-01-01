// Every assignment, grouped by how soon it needs attention.
import { get } from "../api.js";
import { addDays, today } from "../dates.js";
import { h, badge, button, empty, stripe } from "../ui.js";
import { openAssignment, openDue, openNewAssignment, progressButtons, statusBadge } from "../editors.js";

export async function render(main) {
  const all = await get("/assignments");
  main.append(h("div", { class: "page-head" }, h("h1", {}, "Assignments")));
  if (!all.length) {
    main.append(empty("No assignments yet", "Add one with a title, a subject and a due date. Everything else can wait.", button("Add assignment", () => openNewAssignment(), { class: "primary" })));
    return;
  }
  const soon = addDays(today(), 7), open = all.filter((a) => a.status !== "submitted");
  const group = (title, rows) => rows.length && h("section", { class: "card" }, h("h2", {}, title), h("ul", { class: "list" }, rows.map(row)));
  main.append(...[
    group("Overdue", open.filter((a) => a.overdue)),
    group("Due in the next 7 days", open.filter((a) => !a.overdue && a.due_date <= soon)),
    group("Later", open.filter((a) => !a.overdue && a.due_date > soon)),
    !open.length && h("p", {}, "Everything is submitted."),
  ].filter(Boolean));
  const done = all.filter((a) => a.status === "submitted").reverse();
  if (done.length) main.append(h("details", { class: "card" }, h("summary", {}, `Submitted (${done.length})`), h("ul", { class: "list" }, done.map(row))));
}

function row(a) {
  const finished = a.steps.filter((s) => s.completed_at).length;
  return h("li", {}, stripe(a.color), h("div", { class: "grow stack" },
    h("p", {}, h("button", { class: "link", type: "button", onclick: () => openAssignment(a.id) }, a.title), " ", statusBadge(a), " ", a.overdue && badge("Overdue", "bad")),
    h("p", { class: "small" }, `${a.subject_name}. Due ${a.due_label}.`, a.steps.length ? ` ${finished} of ${a.steps.length} steps done.` : ""),
    h("div", { class: "row small-buttons" }, button("Change date", () => openDue(a.id), { "aria-label": `Change date: ${a.title}` }), progressButtons(a).filter(Boolean))));
}
