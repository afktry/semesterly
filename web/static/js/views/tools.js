import { get, put, post, ApiError } from "../api.js";
import { h, field, input, select, button, form, confirm } from "../ui.js";
import { addDays, today, sayDate } from "../dates.js";

const lines = value => value.split("\n").map(x => x.trim()).filter(Boolean);
const area = (name, maxlength) => h("textarea", { name, maxlength });
const number = (name, min, max, value) => input(name, { type: "number", min, max, value, required: true });

export async function render(main) {
  const [settings, subjects, account] = await Promise.all([get("/settings"), get("/subjects"), get("/account")]);
  let state = settings.tools || { version: 0, entries: [], digest: false };
  const history = h("div", { class: "stack" });
  const digest = h("div", { class: "stack" });
  async function save(changes) {
    state = await put("/tools", { ...state, ...changes });
    draw();
  }
  const record = (kind, date, text) => save({ entries: [{ kind, date, text }, ...state.entries] });
  function draw() {
    const list = state.entries.map((entry, i) => h("li", {},
      h("div", { class: "grow" }, h("strong", {}, entry.kind + " · " + sayDate(entry.date)),
        h("p", { class: "prewrap" }, entry.text)),
      button("Delete", async () => {
        if (await confirm("Delete entry?", "This removes the saved entry.", "Delete")) {
          await save({ entries: state.entries.filter((_, n) => n !== i) });
        }
      }, { class: "small quiet" })));
    const month = today().slice(0, 7);
    const spent = state.entries.filter(e => e.kind === "Budget" && e.date.startsWith(month))
      .reduce((sum, e) => sum + (parseFloat(e.text.slice(1)) || 0), 0);
    history.replaceChildren(h("h2", {}, "Saved entries"), spent ? "Spent this month · ₹" + spent.toFixed(2) : "", list.length ? h("ul", { class: "list" }, list) : "No entries yet.");
  }
  const topics = area("topics", 2000), papers = area("papers", 10000);
  const exam = input("exam", { type: "date", min: addDays(today(), 1), required: true });
  const minutes = number("minutes", 5, 720, 45);
  const output = h("div", { class: "stack" }), questions = h("div", { class: "prewrap" });
  const subject = select("subject", [["", "Choose a subject"], ...subjects.map(s => [s.id, s.name])]);
  const revision = form({ submit: "Build revision plan", body: [
    field("Subject", subject),
    button("Load syllabus topics", async () => {
      if (!subject.value) throw new ApiError("Choose a subject first.", 422);
      const data = await get("/subjects/" + subject.value + "/materials");
      output.replaceChildren();
      questions.replaceChildren();
      topics.value = [...new Set([...lines(topics.value), ...data.topics.map(t => t.title)])].join("\n");
    }, { class: "small" }),
    field("Topics, one per line", topics),
    field("Past questions", papers, { hint: "One per line, e.g. CAT 1 | Q3 Explain recursion. Use the same paper name for each of its questions." }),
    h("div", { class: "cols" }, field("Exam date", exam), field("Minutes per day", minutes))
  ], onsave: async () => {
    if (!revision.reportValidity()) return;
    if (!lines(topics.value).length) throw new ApiError("Enter at least one topic.", 422);
    const days = (Date.parse(exam.value) - Date.parse(today())) / 86400000;
    const rows = lines(papers.value).map(line => {
      const [paper, ...question] = line.split("|");
      return [paper.trim(), question.join("|").trim()];
    }).filter(r => r[0] && r[1]);
    if (rows.length !== lines(papers.value).length) throw new ApiError("Use Paper name | Question on each line.", 422);
    const ranked = [...new Set(lines(topics.value))].map(topic => {
      const hits = rows.filter(([, q]) => q.toLowerCase().includes(topic.toLowerCase()));
      return { topic, hits, count: new Set(hits.map(r => r[0].toLowerCase())).size };
    }).sort((a,b) => b.count - a.count);
    const perDay = Math.ceil(ranked.length / days);
    if (days < 1 || !Number.isFinite(days)) throw new ApiError("Choose a future exam date.", 422);
    if (perDay > Number(minutes.value)) throw new ApiError("Allow at least one minute per topic or reduce the list.", 422);
    const plan = ranked.map(({topic, hits, count}, i) => {
      const day = Math.floor(i * days / ranked.length);
      const share = Math.ceil((day + 1) * ranked.length / days) - Math.ceil(day * ranked.length / days);
      return sayDate(addDays(today(), day)) + " · " + topic + " · " + (Number(minutes.value)/share).toFixed(1) +
        " min · " + count + (count === 1 ? " paper" : " papers") + hits.map(r => "\n  " + r.join(" | ")).join("");
    }).join("\n");
    const text = (subject.value ? subject.selectedOptions[0].text + "\n" : "") + plan;
    output.replaceChildren(h("p", { class: "hint" }, "Exact topic mentions only. A few papers give limited evidence. This is a first pass, with remaining days for review."),
      h("p", { class: "prewrap" }, text), text.length <= 6000 ? button("Save plan", async el => {
        await record("Revision", exam.value, text);
        el.disabled = true;
      }) : "Shorten the list to save this plan.");
  }});
  for (const event of ["input","change"]) revision.addEventListener(event, () => { output.replaceChildren(); questions.replaceChildren(); });
  const kind = select("kind", ["Sleep","Meal","Fitness","Budget"].map(k => [k,k]));
  const date = input("date", { type: "date", value: today(), required: true });
  const amount = input("amount", {type:"number", step:"0.01", min:"0.01", max:"10000000"});
  const cost = field("Expense in rupees", amount);
  cost.hidden = true;
  kind.onchange = () => {
    cost.hidden = kind.value !== "Budget";
    amount.required = !cost.hidden;
    amount.disabled = cost.hidden;
  };
  const note = input("note", { required: true, maxlength: 240 });
  const log = form({ submit: "Save entry", body: [field("Category", kind), field("Date", date), cost,
    field("Details", note, { hint: "For example, 7 hours of sleep, a 3 km run or ₹120 for lunch." })],
    onsave: async () => {
      if (!log.reportValidity() || !note.value.trim()) return;
      const price = kind.value === "Budget" ? "₹" + Number(amount.value).toFixed(2) + " · " : "";
      await record(kind.value, date.value, price + note.value.trim());
      amount.value = "";
      note.value = "";
    }});
  const attendance = form({ submit: "Save attendance estimate", body: [
    field("Course", input("course", { required: true, maxlength: 100 })),
    h("div", { class: "cols" }, field("Attended", number("attended", 0, 10000)), field("Classes held", number("held", 1, 10000)),
      field("College minimum (%)", number("minimum", 1, 100)))],
    onsave: async d => {
      if (!attendance.reportValidity()) return;
      if (+d.attended > +d.held) throw new ApiError("Check the number attended.", 422);
      if (!d.course.trim()) throw new ApiError("Enter a course name.", 422);
      const rate = 100 * d.attended / d.held;
      await record("Attendance", today(), d.course + " · " + d.attended + "/" + d.held + " (" + rate.toFixed(2) + "%) · " +
        (rate >= +d.minimum ? "Meets" : "Below") + " " + d.minimum + "% minimum");
    }});
  async function news() {
    digest.replaceChildren(button(state.digest ? "Turn off weekly updates" : "Enable weekly updates", async () => {
      await save({digest: !state.digest}); await news();
    }));
    if (!state.digest) return;
    try {
      const items = await get("/tools/digest");
      if (!state.digest) return;
      if (!items.length) digest.append("No new stories in the past seven days.");
      for (const item of items) digest.append(h("a", { href: item.link, target: "_blank", rel: "noreferrer" }, item.title + " · " + item.date));
    } catch (error) { digest.append(error.message); }
  }
  const alerts = h("div", {class:"stack"});
  function drawAlerts() {
    if (!("Notification" in window)) {
      alerts.replaceChildren("Desktop alerts are unavailable in this browser.");
      return;
    }
    const on = localStorage.getItem("semesterly-alerts") === "yes" && Notification.permission === "granted";
    alerts.replaceChildren(button(on ? "Disable desktop reminders" : "Enable desktop reminders", async () => {
      if (!on && await Notification.requestPermission() !== "granted") {
        throw new ApiError("Allow notifications in browser settings to enable alerts.", 422);
      }
      localStorage.setItem("semesterly-alerts", on ? "no" : "yes");
      drawAlerts();
    }));
  }
  try { drawAlerts(); } catch { alerts.append("Browser storage is unavailable."); }
  const panel = (title, ...children) => h("details", {class:"card"}, h("summary", {}, title), ...children);
  main.append(h("div", {class:"page-head"}, h("h1", {}, "Student tools"), h("a", {href:"#/settings"}, "Settings")),
    h("p", {class:"muted"}, account.cloud ? "Saved entries, including personal logs, sync to your cloud planner." : "Saved entries stay with this local planner."),
    panel("Exam preparation", revision, output,
      h("p", {class:"hint"}, "Practice questions send the topics and past questions above to OpenRouter and a free model. Remove personal details first."),
      button("Generate AI practice questions", async () => {
        if (!topics.value.trim()) throw new ApiError("Enter your topics first.", 422);
        const input = {topics: topics.value, papers: papers.value};
        questions.setAttribute("role", "status");
        questions.textContent = "Generating five practice questions...";
        let result;
        try {
          result = await post("/tools/practice", input);
        } catch (error) {
          questions.textContent = error.message;
          return;
        }
        if (input.topics !== topics.value || input.papers !== papers.value) return;
        questions.replaceChildren(h("strong", {}, "AI draft · Check against your syllabus"), h("p", {}, result.draft));
      }), questions),
    panel("Attendance", h("p", {}, "Use confirmed totals and your college’s percentage rule. This estimate cannot determine exam eligibility."), attendance),
    panel("Sleep, meals, fitness and budget", log),
    panel("Desktop reminders", h("p", {}, "Show a notification for new reminders while Semesterly is open. Applies to this browser."), alerts),
    panel("This week in AI · ScienceDaily", digest),
    h("section", {class:"card"}, history));
  draw();
  news();
}
