// Small building blocks for every screen: elements, dialogs, forms, toasts.
import { ApiError } from "./api.js";

const SVG_TAGS = new Set(["svg", "path", "circle", "ellipse", "rect", "g", "line"]);

// h("button", { class: "btn", onclick: save }, "Save") makes a real element.
// Text is always added as text, never as HTML, so nothing typed can run as code.
export function h(tag, props = {}, ...children) {
  const el = SVG_TAGS.has(tag) ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) el.addEventListener(name.slice(2), value);
    else if (name === "style") for (const [k, v] of Object.entries(value)) el.style.setProperty(k, v);
    else if (name === "value") el.value = value;
    else el.setAttribute(name, value === true ? "" : value);
  }
  el.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

let counter = 0;

// A labelled input. `name` matches the server's field name, so server errors
// land beside the right input.
export function field(label, input, { hint, optional } = {}) {
  const id = `f${++counter}`;
  input.id = id;
  input.setAttribute("aria-describedby", `${id}-hint ${id}-error`);
  return h("div", { class: "field", "data-field": input.name },
    h("label", { for: id }, label, optional && h("span", { class: "muted" }, " (optional)")),
    input,
    hint && h("p", { class: "hint", id: `${id}-hint` }, hint),
    h("p", { class: "error", id: `${id}-error`, hidden: true }));
}

export const input = (name, props = {}) => h("input", { name, type: "text", autocomplete: "off", ...props });
export function select(name, options, value, props = {}) {
  const el = h("select", { name, ...props }, options.map(([v, text]) => h("option", { value: v }, text)));
  if (value !== undefined && value !== null) el.value = value;
  return el;
}

function showErrors(form, error) {
  const fields = error?.fields || {}, known = (name) => form.querySelector(`.field[data-field="${CSS.escape(name)}"]`);
  const elsewhere = Object.keys(fields).filter((name) => !known(name)).map((name) => fields[name]);
  form.querySelectorAll(".field").forEach((f) => {
    const message = error?.fields?.[f.dataset.field];
    const p = f.querySelector(".error"), control = f.querySelector("input, select, textarea");
    p.textContent = message || "";
    p.hidden = !message;
    if (message) control.setAttribute("aria-invalid", "true"); else control.removeAttribute("aria-invalid");
  });
  const box = form.querySelector(".form-error");
  // Say it here when there is no input to put the message beside.
  box.textContent = elsewhere.length ? elsewhere.join(" ") : error?.message || "";
  box.hidden = !error;
  if (error) (form.querySelector("[aria-invalid]") || box).focus();
}

// A form that saves once, keeps what was typed if saving fails, and shows
// success only after `onsave` has finished.
export function form({ body, submit = "Save", onsave, extra }) {
  const button = h("button", { class: "btn primary", type: "submit" }, submit);
  const el = h("form", { class: "form", novalidate: true }, body,
    h("p", { class: "form-error", role: "alert", tabindex: "-1", hidden: true }),
    h("div", { class: "row end" }, extra, button));
  let busy = false;
  el.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;                       // a double click counts once
    busy = true;
    button.disabled = true;
    button.textContent = "Saving…";
    showErrors(el, null);
    try {
      await onsave(Object.fromEntries(new FormData(el)), el);
    } catch (error) {
      if (!(error instanceof ApiError)) console.error(error);
      showErrors(el, error instanceof ApiError ? error : new ApiError("Something went wrong. Your input is still here.", 0));
      button.textContent = error.body?.retry || "Try again";
    } finally {
      busy = false;
      button.disabled = false;
      if (button.textContent === "Saving…") button.textContent = submit;
    }
  });
  return el;
}

// A modal dialog. The browser traps focus, and Escape closes it.
export function dialog(title, ...content) {
  const el = h("dialog", { "aria-label": title, class: "dialog" },
    h("div", { class: "dialog-head" }, h("h2", {}, title),
      h("button", { class: "btn quiet", type: "button", onclick: () => el.close() }, "Close")),
    h("div", { class: "dialog-body" }, content));
  const opener = document.activeElement;
  el.addEventListener("close", () => { el.remove(); if (opener?.isConnected) opener.focus(); });
  document.body.append(el);
  el.showModal();
  return el;
}

export function closeDialogs() {
  document.querySelectorAll("dialog[open]").forEach((d) => d.close());
}

// Ask before something large. Resolves to true or false.
export function confirm(title, message, yes) {
  return new Promise((resolve) => {
    let answer = false;
    const box = dialog(title, h("p", {}, message), h("div", { class: "row end" },
      h("button", { class: "btn", type: "button", onclick: () => box.close() }, "Cancel"),
      h("button", { class: "btn danger", type: "button", onclick: () => { answer = true; box.close(); } }, yes)));
    box.addEventListener("close", () => resolve(answer));
  });
}

export function toast(message, { action, onaction, error = false, stay = false } = {}) {
  const host = document.getElementById("toasts");
  const el = h("div", { class: `toast${error ? " bad" : ""}` }, h("span", {}, message),
    action && h("button", { class: "btn small", type: "button", onclick: () => { el.remove(); onaction(); } }, action),
    h("button", { class: "btn small quiet", type: "button", "aria-label": "Dismiss message", onclick: () => el.remove() }, "✕"));
  // An open dialog covers the page, so its messages must sit inside it.
  (([...document.querySelectorAll("dialog[open]")].pop()) || host).append(el);
  const most = window.innerWidth < 760 ? 2 : 3;    // leave room to see the page
  while (host.children.length > most) host.firstChild.remove();
  if (!stay) setTimeout(() => el.remove(), 9000);
  return el;
}

// Run a button's action once and report a failure where the student can see it.
export function button(text, action, props = {}) {
  const el = h("button", { type: "button", ...props, class: `btn ${props.class || ""}` }, text);
  let busy = false;                         // not "disabled", which would drop keyboard focus
  el.addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    el.setAttribute("aria-busy", "true");
    try { await action(el); }
    catch (error) {
      if (!(error instanceof ApiError)) console.error(error);
      toast(error instanceof ApiError ? error.message : "Something went wrong. Try again.", { error: true });
    }
    finally { busy = false; el.removeAttribute("aria-busy"); }
  });
  return el;
}

export const badge = (text, kind = "") => h("span", { class: `badge ${kind}` }, text);
export const stripe = (color) => h("span", { class: "stripe", style: { "--subject": color }, "aria-hidden": "true" });
export const empty = (title, text, ...actions) => h("div", { class: "empty" }, h("h2", {}, title), h("p", {}, text), h("div", { class: "row" }, actions));
