// The "here is a time that fits" card, used on Today and in the session dialog.
// Nothing moves until the student presses a button.
import { get, post, patch, newId, ApiError } from "./api.js";
import { today, nowTime, sayMinutes } from "./dates.js";
import { h, button, field, form, input, toast } from "./ui.js";
import { saved, go } from "./app.js";
import { openDue } from "./editors.js";

const passedOn = new Map(); // slots the student said no to, kept until the page reloads

// work: { assignment_id, step_id, session_id, minutes }. session_id means "move this one".
export function suggestion(work, { ondone = () => {}, title } = {}) {
  const key = work.session_id || `${work.assignment_id}/${work.step_id || ""}`;
  const box = h("div", { class: "suggest" }, h("p", { class: "muted" }, "Looking for a free time…"));
  const id = newId();
  let minutes = work.minutes;

  async function save(slot, allow = false) {
    const body = { date: slot.date, time: slot.time, minutes: Number(slot.minutes), allow_problems: allow };
    const result = work.session_id ? await patch(`/sessions/${work.session_id}`, body)
      : await post("/sessions", { id, assignment_id: work.assignment_id, step_id: work.step_id || null, ...body });
    passedOn.delete(key);
    ondone();
    await saved(`Work planned for ${result.item.label}. The deadline is still ${result.item.due_label}.`, result);
  }
  async function accept(slot) {
    try { await save(slot); }
    catch (error) {
      if (!(error instanceof ApiError) || !error.problems.length) throw error;
      toast(`That time is no longer free. ${error.problems.join(". ")}.`, { error: true });
      await draw();
    }
  }

  async function draw(open = false) {
    const query = new URLSearchParams({ assignment_id: work.assignment_id });
    if (work.step_id) query.set("step_id", work.step_id);
    if (work.session_id) query.set("session_id", work.session_id);
    if (minutes) query.set("minutes", minutes);
    for (const d of passedOn.get(key) || []) query.append("declined", d);
    let s;
    try { s = await get(`/suggest?${query}`); }
    catch (error) { box.replaceChildren(h("p", { class: "error" }, error.message), button("Try again", () => draw())); return; }

    const others = h("div", { class: "others", hidden: !open }, choices(s), manual(s));
    box.replaceChildren(...[
      title && h("h3", {}, title),
      s.slot ? h("p", { class: "slot" }, h("strong", {}, s.slot.label)) : h("p", { class: "notice" }, s.shortfall.message),
      s.slot && h("p", { class: "small muted" }, s.reason),
      s.assumption && h("p", { class: "small muted" }, s.assumption, " ", h("button", { class: "link", type: "button", onclick: () => openDue(work.assignment_id) }, "Add a due time")),
      s.minutes_guessed && h("p", { class: "small muted" }, `${sayMinutes(s.minutes)} is our guess. You can change the length below.`),
      s.split.length > 0 && h("ul", { class: "small" }, s.split.map((p) => h("li", {}, `${p.label} (${sayMinutes(p.minutes)})`))),
      h("div", { class: "row" },
        s.slot && button("Accept this time", () => accept(s.slot), { class: "primary" }),
        s.split.length > 0 && button(`Split into ${s.split.length} sessions`, split.bind(null, s), { class: "primary" }),
        s.slot && button("Not this time", () => { passedOn.set(key, [...(passedOn.get(key) || []), `${s.slot.date}T${s.slot.time}`]); return draw(); }),
        s.shortfall?.kind === "declined" && button("Show them again", () => { passedOn.delete(key); return draw(); }),
        ["too_little", "past", "no_single_gap"].includes(s.shortfall?.kind) && button("Change the due date", () => openDue(work.assignment_id)),
        ["too_little", "no_single_gap"].includes(s.shortfall?.kind) && button("Change study hours", () => go("#/settings")),
        button("Choose another time", (el) => { others.hidden = !others.hidden; el.setAttribute("aria-expanded", String(!others.hidden)); }, { "aria-expanded": String(open) })),
      others].filter(Boolean));
  }

  const split = async (s) => {
    const result = await post("/sessions/split", { assignment_id: work.assignment_id, step_id: work.step_id || null, replaces: work.session_id || null,
      parts: s.split.map((p) => ({ id: newId(), date: p.date, time: p.time, minutes: p.minutes })) });
    ondone();
    await saved(`Planned ${s.split.length} shorter sessions`, result);
  };

  const choices = (s) => s.options.length > 1 && h("div", { class: "row" }, s.options.slice(1).map((o) => button(o.label, () => accept(o), { class: "small" })));

  function manual(s) {
    let allow = false;                       // becomes true after the student has seen the warning
    const start = s.slot || s.options[0] || work.current || { date: today(), time: nowTime() };
    const el = form({
      submit: "Save this time",
      body: h("div", { class: "cols" },
        field("Day", input("date", { type: "date", value: start.date, required: true })),
        field("Start", input("time", { type: "time", value: start.time, required: true })),
        field("Minutes", input("minutes", { type: "number", min: 5, max: 720, step: 5, value: s.minutes, required: true }))),
      onsave: async (data) => {
        try { await save(data, allow); }
        catch (error) {
          if (!error.problems?.length) throw error;
          allow = true;
          throw new ApiError(`${error.problems.join(". ")}. Pick another time, or save it anyway.`, 409, { retry: "Save anyway" });
        }
      },
      extra: button("Find a time for this length", () => { minutes = Number(el.elements.minutes.value) || undefined; return draw(true); }),
    });
    el.addEventListener("input", () => { allow = false; });
    return el;
  }
  draw();
  return box;
}
