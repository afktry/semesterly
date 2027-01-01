// Settings, recent changes and sample data.
import { get, post, patch, del } from "../api.js";
import { h, button, confirm, field, form, input, select, toast } from "../ui.js";
import { offsetChecks, readOffsets } from "../editors.js";
import { refresh, saved, undo } from "../app.js";

function connectionCheck() {
  const status = h("p", { class: "hint", role: "status" }, "Checks the Supabase project connection.");
  const check = button("Check connection", async () => {
    status.className = "hint";
    status.textContent = "Checking Supabase…";
    try {
      const result = await post("/supabase/check");
      status.className = "notice good";
      status.textContent = `Connected to ${result.project}.supabase.co. Cloud sync is off.`;
    } catch (error) {
      status.className = "error";
      status.textContent = error.message;
    }
  }, { class: "small" });
  return h("div", { class: "stack" }, h("div", { class: "row apart" }, h("h3", {}, "Supabase"), check), status);
}

export async function render(main) {
  const [s, zones, changes] = await Promise.all([get("/settings"), get("/timezones"), get("/changes")]);
  const names = zones.includes(s.timezone) ? zones : [s.timezone, ...zones];
  const time = (label, name, value) => field(label, input(name, { type: "time", required: true, value }));
  const count = (label, name, value, hint) => field(label, input(name, { type: "number", required: true, value }), { hint });

  main.append(h("h1", {}, "Settings"),
    h("section", { class: "card" }, h("h2", {}, "Planning"), form({
      submit: "Save settings",
      body: [
        field("Time zone", select("timezone", names.map((z) => [z, z.replaceAll("_", " ")]), s.timezone), { hint: "Used for today, reminders and planning. Times you already entered keep the same clock time." }),
        h("div", { class: "cols" }, time("Weekdays, study from", "weekday_start", s.study_hours.weekday[0]), time("Weekdays, study until", "weekday_end", s.study_hours.weekday[1])),
        h("div", { class: "cols" }, time("Weekends, study from", "weekend_start", s.study_hours.weekend[0]), time("Weekends, study until", "weekend_end", s.study_hours.weekend[1])),
        h("p", { class: "hint" }, "Suggested times always stay inside these hours and avoid your classes and personal blocks."),
        offsetChecks(s.deadline_offsets, "Remind me before every deadline"),
        h("div", { class: "cols" }, count("Remind me before planned work, in minutes", "session_offset", s.session_offset), count("Usual work session, in minutes", "session_minutes", s.session_minutes, "Used when an assignment has no estimate.")),
      ],
      onsave: async (d, el) => {
        await patch("/settings", { timezone: d.timezone, study_hours: { weekday: [d.weekday_start, d.weekday_end], weekend: [d.weekend_start, d.weekend_end] },
          deadline_offsets: readOffsets(el), session_offset: Number(d.session_offset), session_minutes: Number(d.session_minutes) });
        await saved("Settings saved");
      },
    })),
    h("section", { class: "card" }, h("h2", {}, "Recent changes"), changes.length ? h("ul", { class: "list" }, changes.map((c) => h("li", {}, h("span", { class: "grow" }, c.label, " ", h("span", { class: "muted small" }, c.at.replace("T", " "))),
      button("Undo", () => undo(c.id), { class: "small", "aria-label": `Undo: ${c.label}` })))) : h("p", { class: "muted" }, "Changes you make show up here, so you can undo them.")),
    h("section", { class: "card" }, h("h2", {}, "Account and storage"),
      h("p", {}, "Cloud sync is off. This computer stores each account’s planner and files. To back up all accounts, stop Semesterly and copy the entire web/data folder to a private location."),
      h("div", {}, button("Manage local account", () => document.querySelector("#account").click())),
      connectionCheck(),
      s.sample && h("div", {}, button("Remove sample subjects", async () => {
        if (await confirm("Remove sample subjects?", "This also removes any assignments, exams and files you added to them. Your own subjects stay.", "Remove")) await saved("Removed the sample subjects", await del("/sample"));
      }, { class: "danger" }))));
}
