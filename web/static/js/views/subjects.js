// Subjects: the list, and one page per subject with everything that belongs to it.
import { get, post, patch, del, newId, ApiError } from "../api.js";
import { addDays, DAYS, nowTime, sayDay, sayMinutes, sayTime, today, weekday } from "../dates.js";
import { h, badge, button, confirm, dialog, empty, field, form, input, select, stripe, toast } from "../ui.js";
import { go, refresh, saved, where } from "../app.js";
import { openAssignment, openClass, openEditSubject, openExam, openNewAssignment, openNewSubject, statusBadge } from "../editors.js";

const MAX_FILE = 20 * 1024 * 1024;      // the server checks this too

export async function render(main, { id, query }) {
  if (id) await subjectPage(main, id, query);
  else await subjectList(main);
}

// ---------- small helpers ----------

const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const labels = (s) => [s.source === "sample" && badge("Sample", "sample"),
  s.source === "import" && (s.component === "lab" ? badge("Lab", "good") : badge("Theory")),
  s.source === "import" && !s.verified && badge("Name not verified", "warn")];
const textButton = (text, onclick) => h("button", { class: "link", type: "button", onclick }, text);
const list = (rows, props = {}) => h("ul", { ...props, class: `list ${props.class || ""}` }, rows);

// A card with a heading, its buttons and its content.
const section = (title, buttons, ...content) => h("section", { class: "card", "aria-label": title },
  h("div", { class: "row apart" }, h("h2", {}, title), h("div", { class: "row" }, buttons)), content);

// A small button for one row. `data-keep` lets the keyboard stay on it after a redraw.
const rowButton = (text, title, keep, action, props = {}) =>
  button(text, action, { class: "small quiet", "aria-label": `${text}: ${title}`, "data-keep": keep, ...props });

// When a row is deleted its button is gone, so move the keyboard to a button that is still there.
const focusOn = (keep) => document.querySelector(`[data-keep="${keep}"]`)?.focus({ preventScroll: true });

// Search, filter and edit mode live in the address, so a redraw or a reload keeps them.
function setQuery(changes) {
  const { id, query } = where();
  for (const [name, value] of Object.entries(changes)) if (value) query.set(name, value); else query.delete(name);
  history.replaceState(null, "", `#/subjects/${id}${String(query) && `?${query}`}`);
}

// ---------- the list of subjects ----------

async function subjectList(main) {
  const subjects = await get("/subjects");
  const addSubject = (style) => button("Add subject", () => openNewSubject(), { class: style, "data-keep": "add-subject" });
  if (!subjects.length) {
    main.append(h("h1", {}, "Subjects"), empty("No subjects yet", "Import your timetable to add every subject and class at once, or add them one by one. To look around first, load the sample subjects. They are invented and marked Sample.",
      h("a", { class: "btn primary", href: "#/import" }, "Import timetable"), addSubject(),
      button("Load sample subjects", async () => saved("Loaded the sample subjects", await post("/sample")))));
    return;
  }
  main.append(
    h("div", { class: "page-head" }, h("h1", {}, "Subjects"), h("div", { class: "row" }, h("a", { class: "btn", href: "#/import" }, "Import timetable"), addSubject())),
    h("ul", { class: "subject-grid" }, subjects.map((s) => h("li", { class: "card" }, stripe(s.color), h("div", { class: "subject-info" },
      s.code && h("p", { class: "small muted" }, s.code),
      h("h2", {}, h("a", { href: `#/subjects/${s.id}` }, s.name)),
      h("p", { class: "row" }, labels(s)),
      h("p", { class: "small" }, `${count(s.weekly_class_count, "weekly class", "weekly classes")}, ${count(s.open_assignments, "open assignment")}`),
      h("p", { class: "small" }, s.topic_count ? `${s.topics_covered} of ${count(s.topic_count, "topic")} covered` : "No syllabus topics yet"))))));
}

// ---------- one subject ----------

async function subjectPage(main, id, query) {
  const path = `/subjects/${encodeURIComponent(id)}`;
  const [{ subject, weekly_classes: classes, assignments, exams }, all] = await Promise.all([get(path), get(`${path}/materials`)]);
  main.append(
    subjectHead(subject),
    // On a phone these stack in this order, so assignments and classes stay on top.
    h("div", { class: "subject-cols" },
      h("div", {}, assignmentCard(subject, assignments), classCard(subject, classes), examCard(subject, exams)),
      h("div", {}, syllabusCard(subject, all.topics, query.has("edit")), await materialCard(subject, assignments, all, query))));
}

function subjectHead(s) {
  const remove = async () => {
    if (!(await confirm(`Delete ${s.name}?`, "This also deletes its classes, assignments, exams, topics and study materials. You can undo this right after.", "Delete subject"))) return;
    const result = await del(`/subjects/${s.id}`);
    go("#/subjects");       // leave first, because this page has nothing left to show
    await saved(`Deleted ${s.name}`, result);
  };
  return h("header", { class: "subject-head" }, h("a", { href: "#/subjects" }, "All subjects"),
    h("div", { class: "page-head" },
      h("div", { class: "subject-name" }, stripe(s.color), h("div", {}, s.code && h("p", { class: "muted" }, s.code), h("h1", {}, s.name), h("p", { class: "row" }, labels(s)))),
      h("div", { class: "row" }, button("Edit subject", () => openEditSubject(s), { "data-keep": "edit-subject" }), button("Delete subject", remove, { class: "quiet", "data-keep": "delete-subject" }))));
}

function assignmentCard(s, assignments) {
  // The same rule as the server: a date without a time means the end of that day.
  const now = `${today()} ${nowTime()}`;
  const overdue = (a) => a.status !== "submitted" && `${a.due_date} ${a.due_time || "24:00"}` <= now;
  const row = (a) => h("li", {}, h("div", { class: "grow" }, textButton(a.title, () => openAssignment(a.id)),
    h("p", { class: "small" }, `Due ${a.due_label}`), h("p", { class: "row" }, statusBadge(a), overdue(a) && badge("Overdue", "bad"))));
  const open = assignments.filter((a) => a.status !== "submitted"), done = assignments.filter((a) => a.status === "submitted");
  return section("Assignments", button("Add assignment", () => openNewAssignment({ subject_id: s.id }), { class: "small", "data-keep": "add-assignment" }),
    open.length ? list(open.map(row)) : h("p", { class: "muted" }, done.length ? "Everything here is submitted." : "No assignments yet. Add one when you get it, with its due date."),
    done.length > 0 && h("details", {}, h("summary", {}, `Submitted (${done.length})`), list(done.map(row))));
}

function classCard(s, classes) {
  return section("Weekly classes", button("Add class", () => openClass({ subject_id: s.id }), { class: "small", "data-keep": "add-class" }),
    classes.length ? list(classes.map((c) => {
      // Check whether this weekly series has ended.
      const from = c.start_date > today() ? c.start_date : today();
      const next = addDays(from, (c.weekday - weekday(from) + 7) % 7);
      const ended = c.end_date && next > c.end_date;
      const edit = () => {
        if (!c.periods) return openClass({ id: c.id });
        const box = dialog(s.name, h("p", {}, "Choose a weekly period to edit."),
          c.periods.map((p) => button([p.slot, `${sayTime(p.start_time)} to ${sayTime(p.end_time)}`, p.room].filter(Boolean).join(" · "), () => {
            box.close();
            return openClass({ id: p.id });
          })));
      };
      return h("li", {}, h("div", { class: "grow" },
        textButton(`${DAYS[c.weekday]}, ${sayTime(c.start_time)} to ${sayTime(c.end_time)}`, edit),
        h("p", { class: "small muted" }, [c.room || "No room given", c.slots.length ? `Slot${c.slots.length > 1 ? "s" : ""} ${c.slots.join(" + ")}` : "", c.end_date && `${ended ? "Ended" : "Until"} ${sayDay(c.end_date)}`].filter(Boolean).join(", "))));
    })) : h("p", { class: "muted" }, "No classes yet. Add the weekly times, or import your timetable."));
}

function examCard(s, exams) {
  return section("Exams", button("Add exam", () => openExam({ subject_id: s.id }), { class: "small", "data-keep": "add-exam" }),
    exams.length ? list(exams.map((e) => h("li", {}, h("div", { class: "grow" }, textButton(e.title, () => openExam({ id: e.id })), " ", e.exam_date < today() && badge("Past"),
      h("p", { class: "small" }, [sayDay(e.exam_date), e.start_time && sayTime(e.start_time), e.duration_minutes && sayMinutes(e.duration_minutes), e.room].filter(Boolean).join(", "))))))
      : h("p", { class: "muted" }, "No exams yet. Add a date as soon as you know it."));
}

// ---------- syllabus checklist ----------

function syllabusCard(s, topics, editing) {
  const covered = topics.filter((t) => t.covered_at).length;
  const buttons = [
    topics.length > 0 && button(editing ? "Done" : "Edit list", () => { setQuery({ edit: editing ? "" : "1" }); return refresh(); }, { class: "small quiet", "data-keep": "edit-topics", "aria-label": editing ? "Done editing topics" : "Edit list of topics" }),
    button("Add topics", () => openAddTopics(s), { class: "small", "data-keep": "add-topics" })];
  if (!topics.length) return section("Syllabus", buttons, h("p", { class: "muted" }, "No topics yet. Paste your syllabus, one topic per line, and tick off what you have covered."));
  return section("Syllabus", buttons,
    h("div", {}, h("p", {}, h("strong", {}, `${covered} of ${topics.length} covered`)), h("progress", { max: topics.length, value: covered, "aria-label": "Topics covered" })),
    list(topics.map((t, n) => (editing ? editTopicRow(t, n === 0, n === topics.length - 1) : tickRow(t))), { class: "topics" }));
}

function tickRow(t) {
  const tick = async ({ target }) => {
    try {
      const result = await patch(`/topics/${t.id}`, { covered: target.checked });
      await saved(`${target.checked ? "Covered" : "Not covered yet"}: ${t.title}`, result);
    } catch (error) {
      target.checked = !target.checked;       // not saved, so show what is really stored
      toast(error.message, { error: true });
    }
  };
  return h("li", {}, h("label", { class: "check" }, h("input", { type: "checkbox", checked: Boolean(t.covered_at), onchange: tick, "data-keep": `topic-${t.id}` }), h("span", {}, t.title)));
}

function editTopicRow(t, first, last) {
  // At either end the button stays, greyed out, so the keyboard does not lose its place.
  const move = (text, direction, atEnd) => rowButton(text, t.title, `${direction}-${t.id}`, async () => {
    if (!atEnd) await saved(`Moved ${t.title} ${direction}`, await post(`/topics/${t.id}/move`, { direction }));
  }, { "aria-disabled": atEnd && "true" });
  return h("li", {}, h("span", { class: "grow" }, t.title), h("div", { class: "row" },
    move("Up", "up", first), move("Down", "down", last),
    rowButton("Rename", t.title, `rename-${t.id}`, () => openRenameTopic(t)),
    rowButton("Delete", t.title, `delete-${t.id}`, async () => { await saved(`Deleted ${t.title}`, await del(`/topics/${t.id}`)); focusOn("add-topics"); })));
}

function openAddTopics(s) {
  const id = newId();
  const box = dialog("Add topics", form({
    submit: "Add topics",
    body: field("Topics", h("textarea", { name: "text", rows: 8, maxlength: 20000 }), { hint: "Type one, or paste a list with one topic on each line." }),
    onsave: async (data) => {
      const result = await post(`/subjects/${s.id}/topics`, { id, ...data });
      box.close();
      await saved(result.change?.label || "Topics added", result);
    },
  }));
}

function openRenameTopic(t) {
  const box = dialog("Rename topic", form({
    body: field("Topic", input("title", { value: t.title, maxlength: 200 })),
    onsave: async (data) => {
      const result = await patch(`/topics/${t.id}`, data);
      box.close();
      await saved(`Renamed to ${result.item.title}`, result);
    },
  }));
}

// ---------- study materials ----------

async function materialCard(s, assignments, all, query) {
  const wanted = assignments.some((a) => a.id === query.get("assignment")) ? query.get("assignment") : "";
  const search = input("q", { type: "search", value: query.get("q") || "", maxlength: 200 });
  const filter = select("assignment", [["", "All materials"], ...assignments.map((a) => [a.id, `For ${a.title}`])], wanted);
  const status = h("p", { class: "small muted", role: "status" }), results = h("div");
  const add = (text, kind) => button(text, () => openMaterial(s, assignments, kind, { assignment_id: filter.value }), { class: "small", "data-keep": `add-${kind}` });

  let asked = 0;
  async function show() {
    const ticket = ++asked, q = search.value.trim(), assignment_id = filter.value;
    const found = q || assignment_id ? await get(`/subjects/${s.id}/materials?${new URLSearchParams({ q, assignment_id })}`) : all;
    if (ticket !== asked) return;         // a newer search has already started
    const rows = [...found.resources.map((m) => materialRow(s, assignments, m, q)), ...(q && !assignment_id ? found.topics.map(topicResult) : [])];
    status.textContent = q || assignment_id ? (rows.length ? count(rows.length, "match", "matches") : "Nothing matches. Try another word, or choose All materials.") : "";
    results.replaceChildren(...(rows.length ? [list(rows)] : []));
  }
  const changed = async () => {
    if (!results.isConnected) return;     // the student has already left this page
    setQuery({ q: search.value.trim(), assignment: filter.value });
    try { await show(); } catch (error) { toast(error.message, { error: true }); }
  };
  let timer;
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(changed, 250); });
  filter.addEventListener("change", changed);

  await show();
  const files = all.resources.filter(r => r.kind === "file");
  const documentSearch = button("Search inside files", () => {
    const matches = h("div", {class:"stack", role:"status"});
    dialog("Search inside files", form({submit:"Search document", body:[
      field("Document", select("file", files.map(f => [f.id, f.title]))),
      field("Find text", input("query", {maxlength:150}), {hint:"DOCX or the first 50 PDF pages. Up to 10 matches."})
    ], onsave: async d => {
      matches.replaceChildren();
      const hits = await post("/tools/search/" + d.file, {query:d.query});
      matches.replaceChildren(...(hits.length ? hits.map(t => h("p", {class:"prewrap"}, t)) : ["No matches."]));
    }}), matches);
  }, {class:"small"});
  const anything = all.resources.length > 0 || search.value || wanted;
  return section("Study materials", [add("Add note", "note"), add("Add link", "link"), add("Add file", "file"), ...(files.length ? [documentSearch] : [])],
    anything ? [h("div", { class: "cols", role: "search" }, field("Search titles, notes and topics", search), field("Show", filter)), status, results]
      : h("p", { class: "muted" }, "Nothing saved yet. Keep notes, links, and PDF or Word files for this subject here."));
}

const topicResult = (t) => h("li", {}, h("div", { class: "grow" }, h("p", {}, badge("Topic"), " ", t.title), h("p", { class: "small muted" }, t.covered_at ? "Covered" : "Not covered yet")));
const fileKind = (m) => (m.mime === "application/pdf" ? "PDF file" : "Word file");
const sayBytes = (n) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

function materialRow(s, assignments, m, q) {
  const about = [m.kind === "link" && `${m.url.split("/")[2]}, opens in a new tab`, m.kind === "file" && sayBytes(m.size), m.assignment_title && `For ${m.assignment_title}`].filter(Boolean).join(". ");
  let title;
  if (m.kind === "note") {
    const hit = q !== "" && m.body.toLowerCase().includes(q.toLowerCase());      // open the note when the match is inside it
    title = h("details", { open: hit }, h("summary", {}, m.title), h("p", { class: "note-text" }, m.body || "This note has no text yet."));
  } else if (m.kind === "link") title = h("a", { href: m.url, target: "_blank", rel: "noopener noreferrer" }, m.title);
  else if (m.available) title = h("a", { href: `/api/materials/${m.id}/file`, download: true, "aria-label": `Download ${m.title}` }, m.title);
  else title = [m.title, h("p", { class: "notice small" }, "This file is missing from Semesterly's files folder. Delete it here and upload it again.")];
  return h("li", {}, h("div", { class: "grow" }, h("p", {}, badge(m.kind === "file" ? fileKind(m) : m.kind === "link" ? "Link" : "Note")), h("div", { class: "material-title" }, title), about && h("p", { class: "small muted" }, about)),
    h("div", { class: "row" },
      rowButton("Edit", m.title, `edit-${m.id}`, () => openMaterial(s, assignments, m.kind, m)),
      rowButton("Delete", m.title, `delete-${m.id}`, async () => { await saved(`Deleted ${m.title}`, await del(`/materials/${m.id}`)); focusOn(`add-${m.kind}`); })));
}

// Add or edit a note, link or file. A material that already exists has an id.
function openMaterial(s, assignments, kind, m) {
  const id = m.id || newId();
  const title = field("Title", input("title", { value: m.title || "", maxlength: 200 }));
  const parts = {
    note: [title, field("Note", h("textarea", { name: "body", rows: 10, maxlength: 20000, value: m.body || "" }), { optional: true })],
    link: [title, field("Web link", input("url", { type: "url", value: m.url || "", placeholder: "https://" }))],
    file: [m.id ? title : field("PDF or Word file", input("file", { type: "file", accept: ".pdf,.docx,.doc" }), { hint: "Up to 20 MB. The file stays on this computer." })],
  }[kind];
  const attach = field("Assignment", select("assignment_id", [["", "None, it is for the whole subject"], ...assignments.map((a) => [a.id, a.title])], m.assignment_id || ""));
  const box = dialog(`${m.id ? "Edit" : "Add a"} ${kind}`, form({
    submit: m.id ? "Save" : `Add ${kind}`,
    body: [parts, assignments.length > 0 && attach],
    onsave: async (data) => {
      const result = m.id ? await patch(`/materials/${id}`, data) : kind === "file" ? await upload(s, id, data) : await post(`/subjects/${s.id}/materials`, { id, kind, ...data });
      box.close();
      await saved(`${m.id ? "Saved" : "Added"} ${result.item.title}`, result);
    },
  }));
}

function upload(s, id, { file, assignment_id = "" }) {
  if (file.size > MAX_FILE) throw new ApiError("Check the highlighted fields.", 413, { fields: { file: "This file is over 20 MB. Choose a smaller one." } });
  const body = new FormData();
  body.append("file", file);
  return post(`/subjects/${s.id}/materials/file?${new URLSearchParams({ id, assignment_id })}`, body);
}
