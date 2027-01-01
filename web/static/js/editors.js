// The dialogs for adding and changing things. Each one saves through the API
// and then calls saved(), which shows Undo and redraws the screen behind it.
import { get, post, put, patch, del, newId } from "./api.js";
import { DAYS, today, addDays, sayDay, sayTime, sayMinutes, weekday, calendarLimit, firstCalendarDate, sayDate } from "./dates.js";
import { h, badge, button, confirm, dialog, field, form, input, select, stripe, toast } from "./ui.js";
import { saved, go } from "./app.js";
import { openStart } from "./focus.js";
import { suggestion } from "./suggestion.js";

const none = (text) => text || null;               // an empty input means "not given"
const number = (text) => (text ? Number(text) : null);
const minutesInput = (value) => input("estimated_minutes", { type: "number", min: 5, max: 6000, step: 5, inputmode: "numeric", value: value ?? "" });

// ---------- subjects ----------

// A subject menu that can also create a subject, so a new student is never stuck.
async function subjectPicker(chosen) {
  const subjects = await get("/subjects");
  const newSubjectId = newId();
  const name = field("New subject name", input("name", { maxlength: 200 }));
  const menu = select("subject_id", [...(subjects.length ? [["", "Choose a subject"]] : []), ...subjects.map((s) => [s.id, s.code ? `${s.name} (${s.code})` : s.name]), ["new", "Add a new subject…"]],
    chosen || (subjects.length === 1 ? subjects[0].id : subjects.length ? "" : "new"));
  const show = () => { name.hidden = menu.value !== "new"; };
  menu.addEventListener("change", show);
  show();
  return {
    parts: [field("Subject", menu), name],
    // Returns the chosen id, creating the subject first if needed.
    async id(data) {
      if (data.subject_id !== "new") return data.subject_id;
      const { item } = await post("/subjects", { id: newSubjectId, name: data.name });
      // A retry finds the subject from the first try, so carry over a corrected name.
      if (item.name !== data.name.trim()) await patch(`/subjects/${item.id}`, { name: data.name });
      return item.id;
    },
  };
}

export function openNewSubject() {
  const id = newId();
  const box = dialog("Add a subject", form({
    submit: "Add subject",
    body: [field("Name", input("name", { required: true, maxlength: 200 })), field("Course code", input("code", { maxlength: 200 }), { optional: true })],
    onsave: async (data) => {
      const result = await post("/subjects", { id, ...data });
      box.close();
      await saved(`Added ${result.item.name}`, result);
    },
  }));
}

const COLORS = [["#2F6DB5", "Blue"], ["#A23B72", "Plum"], ["#3B7A57", "Green"], ["#B4561F", "Orange"], ["#6A4FA3", "Purple"], ["#1F7A8C", "Teal"], ["#8A6D1B", "Olive"], ["#B03A48", "Red"]];
export function openEditSubject(subject) {
  const box = dialog("Edit subject", form({
    body: [field("Name", input("name", { value: subject.name, maxlength: 200 })), field("Course code", input("code", { value: subject.code, maxlength: 200 }), { optional: true }),
      field("Color", select("color", COLORS, subject.color))],
    onsave: async (data) => {
      const result = await patch(`/subjects/${subject.id}`, data);
      box.close();
      await saved("Subject updated", result);
    },
  }));
}

// ---------- assignments ----------

export async function openNewAssignment({ subject_id, due_date, due_time } = {}) {
  let picker;
  try { picker = await subjectPicker(subject_id); } catch (error) { toast(error.message, { error: true }); return; }
  const id = newId();                               // one id per form: see api.js
  const box = dialog("Add assignment", form({
    submit: "Save assignment",
    body: [
      field("Title", input("title", { required: true, maxlength: 200, placeholder: "Lab report", autofocus: true })),
      ...picker.parts,
      h("div", { class: "cols" },
        field("Due date", input("due_date", { type: "date", required: true, value: due_date || "" })),
        field("Due time", input("due_time", { type: "time", value: due_time || "" }), { optional: true, hint: "Leave empty if you only know the date." })),
      h("details", {}, h("summary", {}, "More details"), h("div", { class: "form" },
        field("Time needed, in minutes", minutesInput(), { optional: true }),
        field("Link", input("link", { type: "url", placeholder: "https://" }), { optional: true }),
        field("Instructions", h("textarea", { name: "instructions" }), { optional: true }))),
    ],
    onsave: async (data, el) => {
      const subject = await picker.id(data);
      try {
        const result = await post("/assignments", { id, title: data.title, subject_id: subject, due_date: data.due_date, due_time: none(data.due_time),
          estimated_minutes: number(data.estimated_minutes), link: data.link, instructions: data.instructions });
        box.close();
        const shown = document.querySelector("[data-start]");
        const visible = shown && data.due_date >= shown.dataset.start && data.due_date <= shown.dataset.end;
        await saved(`Saved ${result.item.title}`, result, visible ? {} : {
          action: { text: `It is due ${sayDay(data.due_date)}.`, label: "Show in calendar" }, onaction: () => go(`#/calendar?date=${data.due_date}`) });
      } catch (error) {
        if (error.fields?.link || error.fields?.estimated_minutes) el.querySelector("details").open = true;
        throw error;
      }
    },
  }));
}

// The one-click date editor.
export async function openDue(id) {
  const a = await get(`/assignments/${id}`);
  const box = dialog(`Due date for ${a.title}`, form({
    submit: "Save date",
    body: [h("div", { class: "cols" },
      field("Due date", input("due_date", { type: "date", required: true, value: a.due_date })),
      field("Due time", input("due_time", { type: "time", value: a.due_time || "" }), { optional: true, hint: "Leave empty if you only know the date." }))],
    onsave: async (data) => {
      const result = await patch(`/assignments/${id}`, { due_date: data.due_date, due_time: none(data.due_time) });
      box.close();
      result.conflicts = result.item.sessions.filter((s) => s.problems.length);
      await saved(`${a.title} is now due ${result.item.due_label}`, result);
      document.dispatchEvent(new CustomEvent("assignment-changed"));
    },
  }));
}

const act = async (id, action, message) => saved(message, await post(`/assignments/${id}/${action}`));
export const statusBadge = (a) => badge(a.status_label, a.status === "submitted" ? "good" : a.work_done ? "warn" : "");

// The buttons that match where an assignment is right now.
export function progressButtons(a, after = () => {}) {
  const run = (action, message) => async () => { await act(a.id, action, message); await after(); };
  if (a.status === "submitted") return [button("Mark as not submitted", run("unsubmit", `${a.title} is open again, and its reminders are back`))];
  return [
    !a.work_done && button("Start work", () => openStart({ assignment_id: a.id, title: a.title }), { class: "primary" }),
    !a.work_done && button("Mark work complete", run("complete-work", `Work complete. ${a.title} still needs to be submitted.`)),
    a.work_done && button("Reopen work", run("reopen-work", `${a.title} is open again`)),
    button("Mark submitted", run("submit", `${a.title} marked submitted. Its reminders are cleared.`), a.work_done ? { class: "primary" } : {}),
  ];
}

const OFFSETS = [[10080, "1 week"], [4320, "3 days"], [1440, "1 day"], [360, "6 hours"], [120, "2 hours"], [30, "30 minutes"]];
export function offsetChecks(chosen, legend) {
  const all = [...OFFSETS, ...chosen.filter((n) => !OFFSETS.some(([o]) => o === n)).map((n) => [n, sayMinutes(n)])];
  return h("fieldset", {}, h("legend", {}, legend), h("div", { class: "row" }, all.map(([n, text]) =>
    h("label", { class: "check" }, h("input", { type: "checkbox", name: "offset", value: String(n), checked: chosen.includes(n) }), text))));
}
export const readOffsets = (el) => [...el.querySelectorAll("[name=offset]:checked")].map((c) => Number(c.value));

// Everything about one assignment. Parts redraw on their own, so half-typed
// text in the details form is never lost when a step is ticked.
export async function openAssignment(id) {
  let a;
  try { a = await get(`/assignments/${id}`); } catch (error) { toast(error.message, { error: true }); return; }
  const top = h("section", { class: "stack" }), steps = h("section", { class: "stack" }), planned = h("section", { class: "stack" }), extra = h("section", { class: "stack" });
  const picker = await subjectPicker(a.subject_id);

  const reload = async () => {
    if (!box.isConnected) return;
    try { a = await get(`/assignments/${id}`); draw(); } catch { box.close(); } // it was deleted or undone
  };
  const redo = (task, message) => async () => { await saved(message, await task()); await reload(); };

  function draw() {
    top.replaceChildren(
      h("div", { class: "row" }, stripe(a.color), h("span", {}, a.subject_name), statusBadge(a), a.overdue && badge("Overdue", "bad")),
      h("div", { class: "row apart due-line" }, h("p", {}, "Due ", h("strong", {}, a.due_label)), button("Change date or time", () => openDue(id), { class: "small" })),
      a.work_done && a.status !== "submitted" ? h("p", { class: "notice" }, "Work complete, awaiting submission. Submit it where your college asks, then mark it submitted here. Reminders stay on until you do.") : "",
      h("div", { class: "row" }, progressButtons(a, reload).filter(Boolean)),
      h("p", { class: "hint" }, "Mark submitted only records what you did. Semesterly does not upload work to a university portal."));

    const open = a.steps.filter((s) => !s.completed_at).length;
    stepList.replaceChildren(...a.steps.map((s) => h("li", {},
      h("label", { class: "check grow" }, h("input", { type: "checkbox", checked: !!s.completed_at, onchange: (e) => redo(() => patch(`/steps/${s.id}`, { completed: e.target.checked }), e.target.checked ? `Finished: ${s.title}` : `Reopened: ${s.title}`)().catch((err) => toast(err.message, { error: true })) }),
        h("span", {}, s.title, " ", h("span", { class: "muted small" }, s.estimated_minutes ? sayMinutes(s.estimated_minutes) : ""))),
      !s.completed_at && !a.work_done && button("Start", () => openStart({ assignment_id: id, step_id: s.id, title: s.title }), { class: "small", "aria-label": `Start work on ${s.title}` }),
      !s.completed_at && !a.work_done && button("Plan", () => openSession({ assignment_id: id, step_id: s.id }), { class: "small", "aria-label": `Plan time for ${s.title}` }),
      button("Delete", redo(() => del(`/steps/${s.id}`), `Deleted step ${s.title}`), { class: "small quiet", "aria-label": `Delete step ${s.title}` }))));
    stepNote.hidden = !(a.steps.length && !open && !a.work_done);

    planned.replaceChildren(h("h3", {}, "Planned work"),
      a.sessions.length ? h("ul", { class: "list" }, a.sessions.map((s) => h("li", {},
        h("div", { class: "grow" }, h("p", {}, s.label, " ", s.done ? badge("Done", "good") : s.unfinished ? badge("Unfinished", "warn") : s.problems.length ? badge("Conflict", "bad") : ""),
          s.step_id && h("p", { class: "small muted" }, s.title), s.problems.map((p) => h("p", { class: "error" }, p))),
        !s.done && button("Move", () => openSession({ ...s, id: s.id }), { class: "small" }),
        button("Remove", redo(() => del(`/sessions/${s.id}`), "Removed a work session"), { class: "small quiet" }))))
        : h("p", { class: "muted" }, "No time planned yet."),
      a.work_done ? "" : h("div", {}, button("Plan a work session", () => openSession({ assignment_id: id }))));

    extra.replaceChildren(h("h3", {}, "Reminders"),
      a.reminders.length ? h("p", {}, `Active until you mark this submitted: ${a.reminders.map((r) => r.label + (r.passed ? " (passed)" : "")).join("; ")}`)
        : h("p", { class: "muted" }, a.status === "submitted" ? "Submitted, so reminders are off." : "No reminders chosen."),
      a.resources.length ? h("div", {}, h("h3", {}, "Materials"), h("ul", {}, a.resources.map((r) => h("li", {}, r.kind === "link" ? h("a", { href: r.url, target: "_blank", rel: "noopener noreferrer" }, r.title)
        : r.kind === "file" ? h("a", { href: `/api/materials/${r.id}/file` }, `Download ${r.title}`) : `Note: ${r.title}`)))) : "",
      h("a", { href: `#/subjects/${a.subject_id}?assignment=${a.id}` }, "Open or add materials for this assignment"));
  }

  const stepList = h("ul", { class: "list" });
  const stepNote = h("p", { class: "notice" }, "All steps are done. If nothing else is left, mark the work complete above.");
  let stepId = newId();
  steps.append(h("h3", {}, "Steps"), stepList, stepNote, form({
    submit: "Add step",
    body: h("div", { class: "cols" }, field("New step", input("title", { maxlength: 200, placeholder: "Draft the outline" })), field("Minutes", minutesInput(), { optional: true })),
    onsave: async (data, el) => {
      const result = await post(`/assignments/${id}/steps/new`, { id: stepId, title: data.title, estimated_minutes: number(data.estimated_minutes) });
      stepId = newId();
      el.reset();
      await saved("Step added", result);
      await reload();
    },
  }));

  const details = h("details", {}, h("summary", {}, "Edit details, instructions and reminder times"), form({
    submit: "Save details",
    body: [field("Title", input("title", { value: a.title, maxlength: 200 })), ...picker.parts,
      field("Time needed, in minutes", minutesInput(a.estimated_minutes), { optional: true }),
      field("Link", input("link", { type: "url", value: a.link }), { optional: true }),
      field("Instructions", h("textarea", { name: "instructions", value: a.instructions }), { optional: true }),
      offsetChecks(a.reminder_offsets, "Remind me before the deadline")],
    onsave: async (data, el) => {
      const result = await patch(`/assignments/${id}`, { title: data.title, subject_id: await picker.id(data), estimated_minutes: number(data.estimated_minutes),
        link: data.link, instructions: data.instructions, reminder_offsets: readOffsets(el) });
      await saved("Details saved", result);
      await reload();
    },
  }));
  const about = h("section", { class: "stack" },
    a.instructions && h("p", { class: "prewrap" }, a.instructions), a.link && h("p", {}, h("a", { href: a.link, target: "_blank", rel: "noopener noreferrer" }, a.link)));

  const box = dialog(a.title, top, about, steps, planned, extra, details, h("div", { class: "row end" }, button("Delete assignment", async () => {
    const result = await del(`/assignments/${id}`);
    box.close();
    await saved(`Deleted ${a.title}`, result);
  }, { class: "danger" })));
  document.addEventListener("assignment-changed", reload);
  box.addEventListener("close", () => document.removeEventListener("assignment-changed", reload));
  draw();
}

// ---------- planned work ----------

export function openSession(work) {
  const moving = Boolean(work.id);
  const box = dialog(moving ? "Move this work session" : "Plan a work session",
    h("p", {}, moving ? `Now planned for ${work.label}. ` : "", "The due date does not change when you plan or move work."),
    (work.problems || []).map((p) => h("p", { class: "error" }, p)),
    suggestion({ assignment_id: work.assignment_id, step_id: work.step_id, session_id: work.id, minutes: work.minutes, current: work }, {
      title: "Suggested time", ondone: () => { box.close(); setTimeout(() => document.dispatchEvent(new CustomEvent("assignment-changed")), 0); } }),
    h("div", { class: "row" }, h("button", { class: "link", type: "button", onclick: () => { box.close(); openAssignment(work.assignment_id); } }, "Open the assignment"),
      moving && button("Remove this session", async () => {
        const result = await del(`/sessions/${work.id}`);
        box.close();
        await saved("Removed a work session", result);
        document.dispatchEvent(new CustomEvent("assignment-changed"));
      }, { class: "danger" })));
}

// ---------- classes and personal blocks ----------

const timeFields = (v = {}) => h("div", { class: "cols" },
  field("Start", input("start_time", { type: "time", required: true, value: v.start_time || "" })), field("End", input("end_time", { type: "time", required: true, value: v.end_time || "" })));
const spanFields = (v = {}) => h("div", { class: "cols" },
  field("First day", input("start_date", { type: "date", value: v.start_date || today() })), field("Last day", input("end_date", { type: "date", value: v.end_date || "" }), { optional: true }));

// Choose between changing one date and changing every week.
function repeatingDialog(title, day, single, series) {
  const panel = h("div");
  const pick = (which) => panel.replaceChildren(which === "one" ? single : series);
  const radio = (value, text, on) => h("label", { class: "check" }, h("input", { type: "radio", name: "scope", value, checked: on, onchange: () => pick(value) }), text);
  pick("one");
  return dialog(title, h("fieldset", {}, h("legend", {}, "What do you want to change?"), h("div", { class: "row" }, radio("one", `Only ${sayDay(day)}`, true), radio("all", "Every week"))), panel);
}

function oneDay(kind, id, day, now, room, finish) {
  const url = `/occurrences/${kind}/${id}/${day}`;
  return form({
    submit: "Save this day only",
    body: [field("Day", input("date", { type: "date", required: true, value: now.date || day })), timeFields(now), room && field("Room", input("room", { value: now.room || "" }), { optional: true })],
    onsave: async (data) => finish(await put(url, data), `Changed ${sayDay(day)} only`),
    extra: button(kind === "class" ? "No class this day" : "Skip this day", async () => finish(await put(url, { cancelled: true }), `Cancelled for ${sayDay(day)}`), { class: "danger" }),
  });
}

export async function openClass({ id, date, item, subject_id } = {}) {
  let picker, row = {};
  try {
    if (id) row = await get(`/classes/${id}`);
    picker = await subjectPicker(row.subject_id || subject_id);
  } catch (error) { toast(error.message, { error: true }); return; }
  const rowId = newId();
  let box;
  const finish = async (result, message) => { box.close(); await saved(message, result); };
  const every = form({
    submit: id ? "Save every week" : "Add class",
    body: [...picker.parts, field("Day", select("weekday", DAYS.map((d, n) => [n, d]), row.weekday ?? (date ? weekday(date) : 0))), timeFields(row),
      field("Room", input("room", { value: row.room || "" }), { optional: true }), spanFields(id ? row : { start_date: date })],
    onsave: async (data) => {
      const body = { subject_id: await picker.id(data), weekday: Number(data.weekday), start_time: data.start_time, end_time: data.end_time, room: data.room, start_date: none(data.start_date), end_date: none(data.end_date) };
      await finish(id ? await put(`/classes/${id}`, body) : await post("/classes", { id: rowId, ...body }), id ? "Changed every week of this class" : "Class added");
    },
    extra: id && button("Delete class", async () => finish(await del(`/classes/${id}`), "Class deleted"), { class: "danger" }),
  });
  // "Only this day" needs the calendar item, because that day may already differ from the usual week.
  box = id && item ? repeatingDialog(item.title, date, oneDay("class", id, date, { date: item.date, start_time: item.start, end_time: item.end, room: item.room }, true, finish), every) : dialog(id ? "Edit class" : "Add a class", every);
}

export async function openBusy({ id, date, time, item } = {}) {
  let row = { weekdays: [], start_date: date, start_time: time };
  try { if (id) row = await get(`/busy/${id}`); } catch (error) { toast(error.message, { error: true }); return; }
  const rowId = newId();
  let box;
  const finish = async (result, message) => { box.close(); await saved(message, result); };
  const every = form({
    submit: id ? "Save" : "Add personal block",
    body: [field("What is it?", input("title", { required: true, maxlength: 200, value: row.title || "", placeholder: "Football practice" })), timeFields(row), spanFields(row),
      h("fieldset", {}, h("legend", {}, "Repeat every week on"), h("div", { class: "row" }, DAYS.map((d, n) => h("label", { class: "check" }, h("input", { type: "checkbox", name: "weekdays", value: String(n), checked: row.weekdays.includes(n) }), d.slice(0, 3)))),
        h("p", { class: "hint" }, "Leave every day unticked for something that happens once, on the first day."))],
    onsave: async (data, el) => {
      const body = { title: data.title, start_time: data.start_time, end_time: data.end_time, start_date: data.start_date, end_date: none(data.end_date), weekdays: [...el.querySelectorAll("[name=weekdays]:checked")].map((c) => Number(c.value)) };
      await finish(id ? await put(`/busy/${id}`, body) : await post("/busy", { id: rowId, ...body }), id ? `Updated ${data.title}` : `Blocked time for ${data.title}`);
    },
    extra: id && button("Delete", async () => finish(await del(`/busy/${id}`), `Deleted ${row.title}`), { class: "danger" }),
  });
  box = id && item && row.weekdays.length ? repeatingDialog(row.title, date, oneDay("busy", id, date, { date: item.date, start_time: item.start, end_time: item.end }, false, finish), every) : dialog(id ? row.title : "Block personal time", every);
}

// ---------- exams ----------

export async function openExam({ id, subject_id, date } = {}) {
  let row = {}, picker;
  try { if (id) row = await get(`/exams/${id}`); picker = await subjectPicker(row.subject_id || subject_id); } catch (error) { toast(error.message, { error: true }); return; }
  const rowId = newId();
  const box = dialog(id ? "Edit exam" : "Add an exam", form({
    submit: id ? "Save exam" : "Add exam",
    body: [field("Name", input("title", { required: true, maxlength: 200, value: row.title || "", placeholder: "CAT 1" })), ...picker.parts,
      h("div", { class: "cols" }, field("Date", input("exam_date", { type: "date", required: true, value: row.exam_date || date || "" })),
        field("Start time", input("start_time", { type: "time", value: row.start_time || "" }), { optional: true }),
        field("Length in minutes", input("duration_minutes", { type: "number", min: 5, max: 720, value: row.duration_minutes ?? "" }), { optional: true })),
      h("p", { class: "hint" }, "With a start time, work is never suggested during the exam. If you leave the length empty, 3 hours are kept free."),
      field("Room", input("room", { value: row.room || "" }), { optional: true })],
    onsave: async (data) => {
      const body = { subject_id: await picker.id(data), title: data.title, exam_date: data.exam_date, start_time: none(data.start_time), duration_minutes: number(data.duration_minutes), room: data.room };
      const result = id ? await put(`/exams/${id}`, body) : await post("/exams", { id: rowId, ...body });
      box.close();
      await saved(id ? "Exam updated" : `Added ${data.title}`, result);
    },
    extra: id && button("Delete exam", async () => { const result = await del(`/exams/${id}`); box.close(); await saved(`Deleted ${row.title}`, result); }, { class: "danger" }),
  }));
}

// Open whatever was clicked in a calendar or list.
export async function openHoliday(date, existing = null) {
  const id = existing?.id || newId();
  const rows = existing ? [] : await get("/holidays");
  const dates = { type: "date", min: firstCalendarDate, max: calendarLimit() };
  const start = input("start_date", { ...dates, required: true, value: existing?.start_date || date });
  const end = input("end_date", { ...dates, value: existing && existing.start_date !== existing.end_date ? existing.end_date : "" });
  const summary = h("p", { class: "notice good", role: "status" });
  function describe() {
    end.min = start.value || firstCalendarDate;
    summary.textContent = !start.value ? "Choose the first day off." : end.value && end.value < start.value ? "The last day must be on or after the first day."
      : end.value && end.value !== start.value ? `No classes from ${sayDate(start.value)} through ${sayDate(end.value)}, inclusive.`
      : `No classes on ${sayDate(start.value)}.`;
  }
  start.oninput = end.oninput = describe;
  describe();
  const remove = async () => {
    if (!await confirm("Remove this break?", "Regular classes will return on dates with no other holiday.", "Remove break")) return;
    const result = await del(`/holidays/${id}`);
    box.close();
    await saved("Break removed", result);
  };
  const list = rows.length ? h("section", { class: "stack" }, h("h3", {}, "Saved holidays and breaks"),
    h("ul", { class: "list" }, rows.map((r) => h("li", {},
      h("div", { class: "grow" }, h("strong", {}, r.title),
        h("p", { class: "small muted" }, sayDate(r.start_date), r.end_date !== r.start_date && ` – ${sayDate(r.end_date)}`)),
      button("Edit", () => { box.close(); return openHoliday(r.start_date, r); }, { class: "small", "aria-label": `Edit ${r.title}` }))))) : null;
  const box = dialog(existing ? "Edit holiday or break" : "Holidays and semester breaks", form({
    body: [
      field("Name", input("title", { value: existing?.title || "", maxlength: 200, placeholder: "Winter break" }), { optional: true }),
      h("div", { class: "cols" }, field("First day off", start), field("Last day off", end, { optional: true, hint: "Leave blank for one day." })),
      summary, h("p", { class: "hint" }, "Theory and labs pause automatically. Exams, deadlines, study sessions and personal events stay on your calendar."),
    ],
    submit: existing ? "Save changes" : "Save holiday or break",
    extra: existing && button("Remove", remove, { class: "danger" }),
    onsave: async (data) => {
      data.end_date ||= null;
      const result = existing ? await put(`/holidays/${id}`, data) : await post("/holidays", { ...data, id });
      box.close();
      await saved(summary.textContent, result);
    },
  }), list);
}

export function openItem(item) {
  if (item.kind === "holiday") return openHoliday(item.date, item);
  if (item.kind === "class" && item.periods) {
    const box = dialog(item.title,
      h("p", {}, `${sayDate(item.date)} · ${sayTime(item.start)} to ${sayTime(item.end)}`),
      h("div", { class: "stack" }, h("p", { class: "muted" }, "Choose a period to edit."),
        item.periods.map((p) => button([`${sayTime(p.start)} to ${sayTime(p.end)}`, p.room].filter(Boolean).join(" · "), () => {
          box.close();
          return openItem(p);
        }))));
    return;
  }
  if (item.kind === "deadline") return openAssignment(item.id);
  if (item.kind === "exam") return openExam({ id: item.id });
  if (item.kind === "class") return openClass({ id: item.id, date: item.occurrence_date, item });
  if (item.kind === "busy") return openBusy({ id: item.id, date: item.occurrence_date, item });
  if (item.done) return openAssignment(item.assignment_id);
  const work = { ...item, label: `${sayDay(item.date)}, ${sayTime(item.start)}`, time: item.start };
  const box = dialog(item.title, h("p", {}, `Planned work: ${work.label}, ${sayMinutes(item.minutes)}`), (item.problems || []).map((p) => h("p", { class: "error" }, p)),
    h("div", { class: "row" }, button("Start work", () => { box.close(); openStart({ assignment_id: item.assignment_id, step_id: item.step_id, title: item.title }); }, { class: "primary" }),
      button("Move or edit", () => { box.close(); openSession(work); }), button("Open assignment", () => { box.close(); openAssignment(item.assignment_id); })));
}

// What to add on a chosen day.
export function openAddOn(date, time) {
  const pick = (text, open) => button(text, () => { box.close(); return open(); });
  const box = dialog(`Add on ${sayDay(date)}`, h("div", { class: "row" },
    pick("Assignment due", () => openNewAssignment({ due_date: date })), pick("Personal block", () => openBusy({ date, time })),
    pick("Class", () => openClass({ date })), pick("Exam", () => openExam({ date })),
    pick("Holiday or break", () => openHoliday(date))));
}
