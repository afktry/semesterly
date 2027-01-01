// Settings, recent changes and sample data.
import { get, post, patch, del } from "../api.js";
import { h, button, confirm, field, form, input } from "../ui.js";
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
  const [s, changes, account] = await Promise.all([get("/settings"), get("/changes"), get("/account")]);
  const count = (label, name, value, hint) => field(label, input(name, { type: "number", required: true, value }), { hint });

  main.append(h("h1", {}, "Settings"),
    h("section", { class: "card" }, h("h2", {}, "Student tools"),
      h("p", {}, "Revision plans, attendance estimates, weekly tech news and personal logs."),
      h("div", {}, h("a", {class:"btn", href:"#/tools"}, "Open student tools"))),
    h("section", { class: "card" }, h("h2", {}, "Planning"), form({
      submit: "Save settings",
      body: [
        offsetChecks(s.deadline_offsets, "Remind me before every deadline"),
        h("div", { class: "cols" }, count("Remind me before planned work, in minutes", "session_offset", s.session_offset), count("Usual work session, in minutes", "session_minutes", s.session_minutes, "Used when an assignment has no estimate.")),
      ],
      onsave: async (d, el) => {
        await patch("/settings", {
          deadline_offsets: readOffsets(el), session_offset: Number(d.session_offset), session_minutes: Number(d.session_minutes) });
        await saved("Settings saved");
      },
    })),
    h("section", { class: "card" }, h("h2", {}, "Recent changes"), changes.length ? h("ul", { class: "list" }, changes.map((c) => h("li", {}, h("span", { class: "grow" }, c.label, " ", h("span", { class: "muted small" }, c.at.replace("T", " "))),
      button("Undo", () => undo(c.id), { class: "small", "aria-label": `Undo: ${c.label}` })))) : h("p", { class: "muted" }, "Changes you make show up here, so you can undo them.")),
    h("section", { class: "card" }, h("h2", {}, "Account and storage"),
      h("p", {}, account.cloud ? "Your planner and saved Student tools entries sync through Supabase." : "Cloud sync is off. This computer stores each account’s planner and files. To back up all accounts, stop Semesterly and copy the entire web/data folder to a private location."),
      h("div", {}, button(account.cloud ? "Manage account" : "Manage local account", () => document.querySelector("#account").click())),
      !account.cloud && connectionCheck(),
      s.sample && h("div", {}, button("Remove sample subjects", async () => {
        if (await confirm("Remove sample subjects?", "This also removes any assignments, exams and files you added to them. Your own subjects stay.", "Remove")) await saved("Removed the sample subjects", await del("/sample"));
      }, { class: "danger" }))));
}
