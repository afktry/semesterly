// Resolve sign-in before loading any planner pages, file links, timers or reminders.
import { get, post, bindProfile, ApiError } from "./api.js";
import { h, field, input, button, dialog, form } from "./ui.js";

const main = document.querySelector("#main");
const account = document.querySelector("#account");
const channel = "BroadcastChannel" in window ? new BroadcastChannel("semesterly-profile") : null;
if (channel) channel.onmessage = () => location.reload();
window.addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });

function switchProfile() {
  channel?.postMessage("changed");
  history.replaceState(null, "", "#/today");
  location.reload();
}

let googleReady;
async function googleLogin(box, first, googleOnly) {
  try {
    const options = await get("/account/google");
    if (!options.configured || !box.isConnected) return;
    box.textContent = "Loading Google sign-in…";
    googleReady ??= new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.onload = resolve;
      script.onerror = reject;
      document.head.append(script);
    });
    await googleReady;
    if (!box.isConnected) return;
    const target = h("div");
    const message = h("p", {class:"hint", role:"status"}, first
      ? "Your first account keeps this planner on this computer. You’ll need it to sign in again."
      : "Each Google account has its own planner on this computer.");
    box.replaceChildren(target, message);
    if (googleOnly) box.append(h("a", {href:"/api/account/google-redirect"}, "Sign in using this tab"));
    if (!googleOnly) box.append(h("p", {class:"muted"}, "Or use a local password"));
    const googleId = window.google.accounts.id;
    googleId.initialize({
      client_id: options.client_id, nonce: options.nonce, auto_select: false,
      callback: async ({credential}) => {
        if (!box.isConnected) return;
        if (first && !window.confirm("Link this computer’s existing planner and files to the Google account you chose? You’ll need this account to reopen them.")) return;
        message.textContent = "Verifying your Google account…";
        try {
          await post("/account/google", {credential, claim_existing:first});
          switchProfile();
        } catch (error) {
          message.textContent = error.message;
          message.append(" ", button("Retry", () => googleLogin(box, first, googleOnly)));
        }
      }
    });
    googleId.renderButton(target, {type:"standard", size:"large", text:"continue_with", shape:"pill"});
  } catch {
    googleReady = null;
    box.replaceChildren("Google sign-in unavailable. ", button("Retry", () => googleLogin(box, first, googleOnly)));
  }
}

function credentials(first, googleOnly = false) {
  const panel = h("div", { class: "stack-lg" });
  function draw(create) {
    const action = create ? "Create account" : "Log in";
    const username = input("username", { required: true, maxlength: 40, autocomplete: "username", autocapitalize: "none", spellcheck: "false" });
    const password = input("password", { type: "password", required: true, maxlength: 256, autocomplete: create ? "new-password" : "current-password" });
    const repeat = input("repeat", { type: "password", required: true, maxlength: 256, autocomplete: "new-password" });
    const claim = input("claim", { type: "checkbox" });
    panel.replaceChildren(
      h("div", { class: "tabs account-tabs", role: "group", "aria-label": "Account options" },
        button("Log in", () => draw(false), { "aria-pressed": String(!create) }),
        button("Create account", () => draw(true), { "aria-pressed": String(create) })),
      h("p", { class: "muted" }, create
        ? (first ? "Your first account keeps the existing planner and files on this computer. After setup, opening the planner requires a login." : "A new account starts with its own empty planner on this computer.")
        : (first ? "This computer has no accounts yet. Create the first account to protect your planner." : "Use the account you created on this computer.")),
      form({
        body: [
          field("Username", username, { hint: create ? "3–40 letters, numbers, periods, underscores or hyphens." : "" }),
          field("Password", password, { hint: create ? "Use at least 15 characters. Save your passphrase somewhere safe. There is no email reset." : "" }),
          create && field("Confirm password", repeat),
          create && first && h("label", { class: "check" }, claim, "This is my planner. Link it to my account."),
        ],
        submit: action,
        onsave: async () => {
          if (create && password.value !== repeat.value) throw new ApiError("The passwords don't match.", 422, { fields: { repeat: "Enter the same password again." } });
          if (create && first && !claim.checked) throw new ApiError("Confirm ownership of the current planner before continuing.", 422);
          await post(create ? "/account/register" : "/account/login", { username: username.value, password: password.value, claim_existing: first && create });
          switchProfile();
        },
      }),
      h("p", { class: "hint" }, "Saved on this computer only. Cloud sync is off."));
  }
  draw(first);
  const google = h("div", {class:"stack"});
  googleLogin(google, first, googleOnly);
  return h("div", {class:"stack-lg"}, google, googleOnly ? null : panel);
}

function openAccount(user) {
  if (!user.username) return dialog("Local account", credentials(true));
  dialog("Your account", h("div", {}, h("h3", {}, user.username),
    h("p", { class: "muted" }, user.cloud ? "Google account · Cloud sync enabled" : "Local account")),
    h("p", {}, user.cloud
      ? (user.google_only ? "Sign in with this Google account from any device to open your planner and hosted uploads." : "Sign in with this Google account to open your cloud planner. Files uploaded here are stored on this computer.")
      : "Your planner and files are saved on this computer."),
    button("Log out", async () => { await post("/account/logout"); switchProfile(); }));
}

async function start() {
  const user = await get("/account");
  if (!user.id) {
    main.replaceChildren(h("section", { class: "card account-screen" }, h("h1", {}, "Welcome to Semesterly"), credentials(false, user.google_only)));
    return;
  }
  bindProfile(user.id);
  const label = user.username ? "Account" : "Log in";
  account.setAttribute("aria-label", label);
  account.title = user.username || label;
  account.append(h("svg", { width: 19, height: 19, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "aria-hidden": "true" },
    h("circle", { cx: 12, cy: 8, r: 4 }), h("path", { d: "M4 21v-1a8 6 0 0 1 16 0v1" })), h("span", { class: "account-word" }, label));
  account.onclick = () => openAccount(user);
  document.querySelector(".top-actions").hidden = false;
  await import("./app.js");
}

start().catch(() => {
  main.replaceChildren(h("p", {}, "Could not open Semesterly. Check that the local server is running."), button("Retry", () => location.reload()));
});
