// Import a timetable in three steps: choose a picture, review the classes,
// preview the changes. Typing classes by hand uses the same review screen.
import { get, post, del, newId } from "../api.js";
import { h, badge, button, confirm, field, input, select, toast } from "../ui.js";
import { DAYS, monday, sayDay, sayTime, today } from "../dates.js";
import { go, refresh, saved, where } from "../app.js";

// The unsaved import. It lives outside render() because a save anywhere else,
// such as Add assignment, redraws this screen and must not lose the typing.
const blank = () => ({ step: "choose", file: null, picture: "", problem: "", message: "", test: false,
  rows: [], campus: null, term: null, start_date: monday(today()), end_date: "", preview: null, choices: {}, remove: new Set(), listOpen: false, listResult: null });
let draft = null;
let activeRead = null;
let checks = 0;      // used to ignore answers that arrive too late

const STEPS = { choose: ["Choose a picture", chooseStep], review: ["Review classes", reviewStep], preview: ["Preview changes", previewStep] };

export async function render(main, { query }) {
  const setup = await get("/timetable");
  draft ||= blank();
  choosePlace(setup.loaded);
  if (query.get("manual") && draft.step === "choose" && !draft.file && !activeRead) startByHand();
  main.append(...[
    h("div", { class: "page-head" }, h("h1", {}, "Import timetable"),
      (draft.file || draft.rows.length > 0) && button("Start again", startAgain, { class: "quiet" })),
    h("ol", { class: "import-steps", "aria-label": "Steps" }, Object.entries(STEPS).map(([key, [title]], n) =>
      h("li", { "aria-current": key === draft.step && "step" }, h("span", { class: "num" }, String(n + 1)), h("span", {}, title)))),
    draft.test && draft.step !== "choose" && h("p", { class: "notice" }, badge("Test data", "sample"), " These classes are made up for testing. They did not come from your picture."),
    draft.problem && h("p", { class: "form-error", role: "alert" }, draft.problem),
    ...STEPS[draft.step][1](setup),
  ].filter(Boolean));
}

function show(step) {
  draft.step = step;
  draft.problem = "";
  return refresh({ focus: true });
}

function reset() {
  if (draft?.picture) URL.revokeObjectURL(draft.picture);
  stopReading();
  draft = blank();
}

async function startAgain() {
  if (draft.rows.length && !await confirm("Start again?", "This clears the classes on this screen. Your calendar stays as it is.", "Start again")) return;
  reset();
  await refresh({ focus: true });
}

// Failures stay on the page, not in a toast, because the student needs to act on them.
async function attempt(action) {
  draft.problem = "";
  try { await action(); }
  catch (error) {
    draft.problem = error.message || "Something went wrong. Try again.";
    if (error.body?.rows) merge(error.body.rows);
    await refresh({ focus: true });
    document.querySelector(".import-rows [aria-invalid]")?.focus();
  }
}

// ---------- step 1: choose a picture ----------

function chooseStep({ reader, loaded }) {
  if (activeRead) return [readingPanel(), h("img", { class: "import-picture", src: draft.picture, alt: "The timetable being read" })];
  const byHand = h("section", { class: "card" }, h("h2", {}, "Enter classes by hand"),
    h("p", {}, "No picture, key or internet needed. Type the course codes too, so that adding a picture later does not create doubles."),
    h("div", {}, button("Enter classes by hand", () => { startByHand(); return show("review"); }, { class: reader.mode === "off" ? "primary" : "" })));
  return [h("div", { class: "import-choices" }, reader.mode === "off" ? noReader(reader) : pictureCard(reader), byHand), listsCard(loaded)];
}

function stopReading() {
  checks++;
  if (activeRead) {
    activeRead.controller.abort();
    clearInterval(activeRead.timer);
    activeRead = null;
  }
}

function readingPanel() {
  const job = activeRead;
  const elapsed = h("span", { class: "num", role: "timer", "aria-label": "Time elapsed" });
  const note = h("p", { class: "hint" });
  const panel = h("section", { class: "read-progress" },
    h("div", { class: "read-spinner", "aria-hidden": "true" }),
    h("div", { role: "status" }, h("h2", {}, "Reading your timetable…"), note),
    elapsed,
    button("Stop waiting", () => { stopReading(); return refresh({ focus: true }); }, { class: "quiet" }));
  function tick() {
    const seconds = Math.floor((performance.now() - job.started) / 1000);
    elapsed.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    const message = job.checking ? "Checking the extracted classes before review."
      : seconds >= 60 ? "Still waiting for the reader. You can stop and retry with the same picture."
      : "Large timetables can take a few minutes. You’ll review the classes before saving.";
    if (note.textContent !== message) note.textContent = message;
  }
  tick();
  clearInterval(job.timer);
  job.timer = setInterval(() => {
    if (!panel.isConnected) clearInterval(job.timer);
    else tick();
  }, 1000);
  return panel;
}

function noReader({ reason }) {
  return h("section", { class: "card" }, h("h2", {}, "Use a picture of your timetable"), h("p", { class: "notice" }, reason),
    h("details", {}, h("summary", {}, "How to set it up"), h("ol", { class: "import-how" },
      h("li", {}, "Make a free key at ", h("a", { href: "https://openrouter.ai/keys", target: "_blank", rel: "noreferrer" }, "openrouter.ai/keys"), "."),
      h("li", {}, "In the Semesterly folder, copy .env.example and name the copy .env"),
      h("li", {}, "Paste your key after OPENROUTER_API_KEY= and save the file."))),
    h("div", {}, button("Check again", () => refresh())));
}

function pictureCard({ mode, model }) {
  const chosen = h("div", { class: "stack" });
  const chooser = input("picture", { type: "file", accept: "image/png,image/jpeg,image/webp" });
  chooser.addEventListener("change", () => {
    const file = chooser.files[0];
    if (!file) return;
    const wrong = !["image/png", "image/jpeg", "image/webp"].includes(file.type) ? "Choose a PNG, JPEG or WebP picture."
      : file.size > 8 * 1024 * 1024 ? "This picture is larger than 8 MB. Choose a smaller one, or take a screenshot of it." : "";
    if (wrong) { chooser.value = ""; toast(wrong, { error: true }); return; }
    if (draft.picture) URL.revokeObjectURL(draft.picture);
    Object.assign(draft, { file, picture: URL.createObjectURL(file), problem: "" });
    document.querySelector(".page-import > .form-error")?.remove();
    drawChosen();
  });

  const warning = mode === "ollama"
    ? h("p", {class:"notice"}, "This image will be read by Ollama on the Semesterly server using " + model + ".")
    : mode === "test"
    ? h("p", { class: "notice" }, badge("Test mode", "sample"), " Your picture is not sent anywhere. Semesterly will show made-up classes.")
    : h("div", { class: "notice stack" }, h("p", {}, h("strong", {}, "Before you send it: "), `a smaller copy of this picture goes over the internet to OpenRouter (openrouter.ai), which passes it to ${model === "openrouter/free" ? "whichever free AI model is available" : `the free AI model ${model}`}. They may keep it or use it to train their models.`),
      h("p", {}, "Crop out your name, photo and registration number first. Semesterly removes hidden details such as location, and does not save the picture."));

  function drawChosen() {
    chosen.replaceChildren(...(!draft.file ? [] : [
      h("img", { class: "import-picture", src: draft.picture, alt: "The picture you chose" }), warning,
      h("div", {}, button(mode === "test" ? "Read it in test mode" : draft.problem ? "Retry with this picture" : "Send picture and read it", sendPicture, { class: "primary" }))]));
  }
  drawChosen();
  return h("section", { class: "card" }, h("h2", {}, "Use a picture of your timetable"),
    field(draft.file ? "Choose a different picture" : "Screenshot or photo", chooser, { hint: "PNG, JPEG or WebP, up to 8 MB. Nothing is sent until you press the button." }), chosen);
}

const base64 = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result.split(",")[1]);
  reader.onerror = () => reject(new Error("This picture could not be opened. Choose it again."));
  reader.readAsDataURL(file);
});

async function sendPicture() {
  if (activeRead || !draft.file) return;
  const file = draft.file;
  const job = { started: performance.now(), controller: new AbortController(), checking: false };
  activeRead = job;
  draft.problem = "";
  await refresh({ focus: true });
  let problem = "";
  try {
    if (job !== activeRead) return;
    const image = await base64(file);
    if (job !== activeRead) return;
    const answer = await post("/timetable/read", { image, name: file.name }, job.controller.signal);
    if (job !== activeRead) return;
    problem = answer.status === "ok" ? "" : answer.message;
    if (!problem) {
      job.checking = true;
      const rows = answer.rows.map((r) => ({ ...r, key: newId(), source: "import" }));
      await check({ fill: true, inputRows: rows, signal: job.controller.signal });
      if (job !== activeRead) return;
      Object.assign(draft, { message: answer.message, test: answer.test_data });
      // Classes that need fixing come first, then the order of the week.
      const order = (r) => `${Object.keys(r.errors).length ? 0 : 1}${r.weekday ?? 7}${r.start_time}`;
      draft.rows.sort((a, b) => order(a).localeCompare(order(b)));
      draft.step = "review";
    }
  } catch (error) { problem = error.message; }
  if (job !== activeRead) return;
  stopReading();
  draft.problem = problem;
  if (where().screen === "import") await refresh({ focus: true });
}

// ---------- step 2: review the classes ----------

const emptyRow = (more) => ({ key: newId(), code: "", name: "", weekday: null, start_time: "", end_time: "", room: "", slot: "", source: "manual", edited: false,
  component: "theory", include: true, filled: "", errors: {}, warnings: [], course: null, known: true, untouched: true, ...more });
const isBlank = (r) => !(r.code || r.name || r.start_time || r.end_time || r.room || r.slot || r.weekday !== null);

function startByHand() {
  stopReading();
  Object.assign(draft, { step: "review", problem: "" });
  if (!draft.rows.length) draft.rows = [emptyRow(), emptyRow(), emptyRow()];
}

// Ask the server what is wrong or worth checking. `fill` also looks up slot labels.
async function check({ fill = false, inputRows = draft.rows, signal } = {}) {
  const ticket = ++checks;
  const { rows } = await post("/timetable/check", { rows: inputRows, campus: draft.campus || "", term: draft.term || "", fill_slots: fill }, signal);
  if (ticket !== checks) return;
  rows.forEach((r) => { r.key ||= newId(); });
  if (fill) {                                     // one slot can become several classes, so take the whole list
    const old = new Map(inputRows.map((r) => [r.key, r]));
    draft.rows = rows.map((r) => ({ ...old.get(r.key), ...r }));
  }
  merge(rows);
}

// Take the server's remarks, but never overwrite what is being typed.
function merge(rows) {
  for (const fresh of rows) {
    const row = draft.rows.find((r) => r.key === fresh.key);
    if (!row) continue;
    row.component ??= fresh.component;
    Object.assign(row, { course: fresh.course, known: fresh.known, errors: fresh.errors, warnings: fresh.warnings });
    if (!row.typedName) row.name = fresh.name;
    if (!row.ticked) row.include = row.source === "manual" || fresh.known;     // unknown codes start unticked
  }
}

function reviewStep({ loaded }) {
  const list = h("ul", { class: "import-rows" }), total = h("p", { class: "muted", role: "status" });
  let drawn = [];
  const update = () => {
    drawn.forEach((r) => r.update());
    const used = draft.rows.filter((r) => !isBlank(r)), off = used.filter((r) => !r.include).length;
    const labs = used.filter((r) => r.include && r.component === "lab").length;
    total.textContent = `${used.length - off} ${used.length - off === 1 ? "class" : "classes"} ticked.${off ? ` ${off} not ticked, so ${off === 1 ? "it" : "they"} will not be added.` : ""}`;
    if (labs) total.textContent += ` ${labs} lab and ${used.length - off - labs} theory periods.`;
  };
  const recheck = async () => { try { await check(); } catch (error) { toast(error.message, { error: true }); } update(); };
  const drawRows = () => {
    drawn = draft.rows.map((row, n) => classRow(row, n, loaded.courses.length > 0, recheck, () => {
      draft.rows = draft.rows.filter((r) => r !== row);
      drawRows();
      (list.children[Math.min(n, list.children.length - 1)]?.querySelector("input") || add).focus();
      recheck();
    }));
    list.replaceChildren(...drawn.map((r) => r.el));
    update();
  };
  const add = button("Add a class", () => {
    draft.rows.push(emptyRow());
    drawRows();
    list.lastChild.querySelector("[name=code]").focus();
  });
  drawRows();

  const day = (name) => input(name, { type: "date", value: draft[name], onchange: (e) => { draft[name] = e.target.value; } });
  return [
    draft.message && h("p", { class: "notice" }, draft.message),
    draft.picture && h("details", { class: "card", open: true }, h("summary", {}, "Your picture"), h("img", { class: "import-picture", src: draft.picture, alt: "Your timetable picture, to compare with the classes below" })),
    h("section", { class: "card" }, h("h2", {}, draft.picture ? "Check each class against your picture" : "Your classes"),
      h("p", { class: "hint" }, "Add one line for each class on each day. A course with three classes a week needs three lines."),
      h("p", { class: "hint" }, "Check the type for each period. Lab and Theory get separate subject pages even when they share a course code."),
      !loaded.courses.length && h("p", { class: "hint" }, "No course list is loaded, so codes and names cannot be checked. Type the course names yourself, or load a list below."),
      placeFields(loaded), list, h("div", { class: "row apart" }, add, total)),
    h("section", { class: "card" }, h("h2", {}, "When do these classes run?"), h("div", { class: "cols import-dates" },
      field("First day of classes", day("start_date"), { hint: "Used for newly added classes." }),
      field("Last day of classes", day("end_date"), { optional: true, hint: "Leave empty if you do not know it yet." }))),
    h("div", { class: "row end" }, button("Preview changes", openPreview, { class: "primary" })),
    listsCard(loaded),
  ];
}

const places = (loaded) => ({
  campus: [...new Set(loaded.slots.map((s) => s.campus))],
  term: [...new Set([...loaded.courses, ...loaded.slots].map((s) => s.term))],
});

// When the lists have only one campus or term, choose it for the student.
function choosePlace(loaded) {
  for (const [name, options] of Object.entries(places(loaded))) {
    if (draft[name] && !options.includes(draft[name])) draft[name] = null;      // that list is gone
    if (draft[name] === null && options.length === 1) draft[name] = options[0];
  }
}

// Campus and term matter only when lists are loaded.
function placeFields(loaded) {
  const choices = places(loaded);
  const pick = (name, label) => {
    if (!choices[name].length) return null;
    const el = select(name, [["", "Not chosen"], ...choices[name].map((c) => [c, c])], draft[name] || "");
    el.addEventListener("change", () => attempt(async () => {
      draft[name] = el.value;
      // Times that came from a slot are looked up again for the new choice.
      draft.rows = draft.rows.map((r) => (r.filled ? { ...r, start_time: "", end_time: "", weekday: r.filled === "day" ? null : r.weekday, filled: "" } : r));
      await check({ fill: true });
      await refresh();
    }));
    return field(label, el);
  };
  const fields = [pick("campus", "Campus"), pick("term", "University / term")].filter(Boolean);
  return fields.length > 0 && h("div", { class: "cols import-place" }, fields);
}

function classRow(row, n, hasList, recheck, remove) {
  const label = () => row.name || row.code || `class ${n + 1}`;
  const controls = {
    code: input("code", { maxlength: 40, autocapitalize: "characters" }), name: input("name", { maxlength: 200 }),
    component: select("component", [["theory", "Theory"], ["lab", "Lab"]]),
    weekday: select("weekday", [["", "Choose"], ...DAYS.map((d, i) => [i, d])]),
    start_time: input("start_time", { type: "time" }), end_time: input("end_time", { type: "time" }), room: input("room", { maxlength: 100 }),
  };
  const titles = { code: "Course code", name: "Course name", component: "Type", weekday: "Day", start_time: "Starts", end_time: "Ends", room: "Room" };
  const fields = Object.fromEntries(Object.entries(controls).map(([name, el]) => [name, field(titles[name], el)]));
  const tick = h("input", { type: "checkbox" }), notes = h("ul", { class: "import-notes" }), removeButton = h("button", { class: "btn small quiet", type: "button", onclick: remove }, "Remove");
  tick.addEventListener("change", () => { Object.assign(row, { include: tick.checked, ticked: true }); recheck(); });

  for (const [name, el] of Object.entries(controls)) {
    el.addEventListener("input", () => {
      row[name] = name !== "weekday" ? el.value : el.value === "" ? null : Number(el.value);
      if (name === "name") row.typedName = el.value !== "";       // stop suggesting names for this class
    });
    el.addEventListener("change", () => {
      if (["code", "component"].includes(name) && !row.typedName) row.name = "";
      if (name === "name") {
        for (const r of draft.rows) if (r === row || (row.code && r.code === row.code && r.component === row.component)) Object.assign(r, { name: row.name, typedName: row.name !== "" });
      }
      if (!["code", "name"].includes(name)) row.edited = row.source === "import";
      if (["weekday", "start_time", "end_time"].includes(name)) row.filled = "";
      recheck();
    });
  }

  function update() {
    for (const [name, el] of Object.entries(controls)) {
      const value = String(row[name] ?? ""), error = !row.untouched && row.include && row.errors[name];
      if (el.value !== value && (el !== document.activeElement || !el.value)) el.value = value;
      const message = fields[name].querySelector(".error");
      message.textContent = error || "";
      message.hidden = !error;
      if (error) el.setAttribute("aria-invalid", "true"); else el.removeAttribute("aria-invalid");
    }
    tick.checked = row.include;
    tick.setAttribute("aria-label", `Add ${label()}`);
    removeButton.setAttribute("aria-label", `Remove ${label()} from this list`);
    const c = row.course;
    const match = row.code && (c
      ? [badge(c.verified ? "Matched, verified" : "Matched, not verified", c.verified ? "good" : ""), ` ${c.name === row.name ? "" : `Listed as ${c.name}. `}${c.term}, from: ${c.source} `]
      : hasList && [badge("Not in your course list", "warn"), row.include ? " " : " Fix the code, or tick this class to add it anyway. "]);
    const slot = row.slot && badge(`Slot ${row.slot}`);
    notes.replaceChildren(...[(match || slot) && h("li", {}, match, slot), ...row.warnings.map((w) => h("li", {}, w))].filter(Boolean));
  }
  const el = h("li", {}, h("fieldset", { "aria-label": `Class ${n + 1}` }, h("label", { class: "check import-tick" }, tick, h("span", { "aria-hidden": "true" }, "Add")), Object.values(fields), removeButton), notes);
  return { el, update };
}

const openPreview = () => attempt(async () => {
  draft.rows = draft.rows.filter((r) => !isBlank(r));
  draft.rows.forEach((r) => { r.untouched = false; });
  if (!draft.rows.length) { draft.rows = [emptyRow()]; throw new Error("Add at least one class first."); }
  draft.preview = await post("/timetable/preview", toSend());
  Object.assign(draft, { choices: {}, remove: new Set() });
  await show("preview");
});

const toSend = () => ({ rows: draft.rows, campus: draft.campus || "", term: draft.term || "", start_date: draft.start_date || null, end_date: draft.end_date || null });

// ---------- step 3: preview and save ----------

const count = (n, one, many) => n > 0 && `${n} ${n === 1 ? one : many}`;
const time = (c) => `${c.component === "lab" ? "Lab" : "Theory"}${c.slot ? ` · ${c.slot}` : ""} · ${DAYS[c.weekday]}, ${sayTime(c.start_time)} to ${sayTime(c.end_time)}${c.room ? `, ${c.room}` : ""}`;
const title = (c) => h("strong", {}, c.name, c.code && c.code !== c.name && h("span", { class: "muted" }, ` ${c.code}`));

function previewStep() {
  const p = draft.preview;
  const card = (heading, rows, line, text) => rows.length > 0 && h("section", { class: "card" }, h("h2", {}, `${heading} (${rows.length})`), text && h("p", { class: "hint" }, text), h("ul", { class: "list" }, rows.map((r) => h("li", {}, line(r)))));
  const plain = (c) => h("div", { class: "grow" }, title(c), h("p", {}, time(c)));

  const changed = (c) => {
    const choice = select("choice", [["keep", "Keep what I have"], ["replace", "Use the new one"], ...(c.can_keep_both ? [["both", "Keep both"]] : [])], draft.choices[c.id] || c.choice);
    choice.addEventListener("change", () => { draft.choices[c.id] = choice.value; });
    return h("div", { class: "grow stack" }, title(c.before), h("p", {}, "Now: ", time(c.before)), h("p", {}, "New: ", time(c.after)),
      c.yours && h("p", { class: "hint" }, "You added or changed this class yourself, so it stays as it is unless you choose something else."),
      field(`What should happen to ${c.before.name}?`, choice));
  };
  const missing = (c) => {
    const tick = h("input", { type: "checkbox" });
    tick.checked = draft.remove.has(c.id);
    tick.addEventListener("change", () => (tick.checked ? draft.remove.add(c.id) : draft.remove.delete(c.id)));
    return h("label", { class: "check grow" }, tick, h("span", {}, "Remove ", title(c), h("br"), time(c)));
  };

  const nothing = !["new_subjects", "subject_changes", "new", "changed", "missing"].some((k) => p[k].length);
  return [
    nothing && h("div", { class: "empty" }, h("h2", {}, "Nothing to add"), h("p", {}, "Every class you ticked is already in your calendar."), h("a", { class: "btn primary", href: "#/calendar" }, "Open calendar")),
    card("New subjects", p.new_subjects, (s) => h("div", { class: "grow" }, title(s), s.name === s.code && h("p", { class: "hint" }, "No name yet. You can go back and type one, or do it later on the subject page."))),
    card("Changes to your subjects", p.subject_changes, (s) => h("p", {}, s.before.name, s.before.name !== s.name && [" becomes ", h("strong", {}, s.name)], s.before.code !== s.code && [s.before.name !== s.name && " and", " gets the code ", h("strong", {}, s.code)])),
    card("New classes", p.new, plain, `Every week from ${sayDay(p.start_date)}${p.end_date ? ` until ${sayDay(p.end_date)}` : ", with no last day set"}.`),
    card("Classes with a different time or room", p.changed, changed),
    card("In your calendar, but not in this timetable", p.missing, missing, "These stay in your calendar. Tick the ones you want to remove."),
    p.unchanged.length > 0 && h("details", { class: "card" }, h("summary", {}, `Already in your calendar (${p.unchanged.length})`), h("ul", { class: "list" }, p.unchanged.map((c) => h("li", {}, plain(c))))),
    h("div", { class: "row end" }, button("Back to review", () => show("review")), !nothing && button("Save to my calendar", save, { class: "primary" })),
  ];
}

const save = () => attempt(async () => {
  const result = await post("/timetable/confirm", { ...toSend(), version: draft.preview.version, choices: draft.choices, remove: [...draft.remove] });
  const c = result.counts;
  const parts = [count(c.subjects, "new subject", "new subjects"), count(c.classes, "class added", "classes added"), count(c.changed, "class changed", "classes changed"), count(c.removed, "class removed", "classes removed")].filter(Boolean);
  reset();
  await saved(result.change ? `Timetable saved${parts.length ? `: ${parts.join(", ")}` : ""}` : "Nothing changed in your calendar", result);
  go("#/calendar");
});

// ---------- course names and slot timings ----------

function listsCard(loaded) {
  const lines = [...loaded.courses.map((l) => ["course", "courses", l]), ...loaded.slots.map((l) => ["slot time", "slot times", l])];
  const chooser = input("catalog", { type: "file", accept: ".csv,.json" });
  const after = async (result) => {
    draft.listResult = result.counts && result;
    choosePlace(result.loaded);
    if (draft.rows.length) await check({ fill: true });
    await refresh();
  };
  chooser.addEventListener("change", () => attempt(async () => {
    const file = chooser.files[0];
    if (!file) return;
    if (file.size > 1_000_000) throw new Error("This file is too large to be a course list.");
    await after(await post("/timetable/catalog", { filename: file.name, text: await file.text() }));
  }));
  const result = draft.listResult;
  const box = h("details", { class: "card", open: draft.listOpen }, h("summary", {}, `Course names and slot timings${lines.length ? "" : " (optional)"}`),
    h("div", { class: "stack" },
      h("p", {}, "Load a file to match course codes with official names, and slot labels with times. Add a university column to separate schools that use the same course codes and term names. The file format is explained in web/sample_data/README.md."),
      lines.length ? h("ul", { class: "list" }, lines.map(([one, many, l]) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, count(l.count, one, many)), h("p", { class: "muted" }, [l.campus, l.term, `from: ${l.source}`].filter(Boolean).join(", "))), badge(l.verified ? "Verified" : "Not verified", l.verified ? "good" : "warn"))))
        : h("p", { class: "muted" }, "No lists are loaded."),
      result && h("div", { role: "status", class: "stack" }, h("p", {}, `Loaded ${[count(result.counts.courses, "course", "courses"), count(result.counts.slots, "slot time", "slot times")].filter(Boolean).join(" and ") || "nothing"}.`),
        result.problems.length > 0 && h("div", { class: "notice" }, h("p", {}, "These lines were skipped:"), h("ul", {}, result.problems.slice(0, 20).map((p) => h("li", {}, p)), result.problems.length > 20 && h("li", {}, `and ${result.problems.length - 20} more`)))),
      field("Load a CSV or JSON file", chooser),
      lines.length > 0 && h("div", {}, button("Forget these lists", async () => {
        if (!await confirm("Forget the loaded lists?", "Subjects and classes you already added stay. You can load the file again.", "Forget lists")) return;
        await after(await del("/timetable/catalog"));
      }, { class: "small" }))));
  box.addEventListener("toggle", () => { draft.listOpen = box.open; });
  return box;
}
