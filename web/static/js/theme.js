// Apply the saved theme before the page renders. Follow the device until a choice is made.
(() => {
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  let choice;
  try { choice = localStorage.getItem("semesterly-theme"); } catch {}
  if (choice !== "light" && choice !== "dark") choice = null;
  const apply = () => {
    const dark = (choice || (media.matches ? "dark" : "light")) === "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    const toggle = document.getElementById("theme-toggle");
    if (toggle) {
      toggle.textContent = dark ? "Light mode" : "Dark mode";
      toggle.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    }
  };
  apply();
  media.addEventListener("change", () => { if (!choice) apply(); });
  document.addEventListener("DOMContentLoaded", () => {
    apply();
    document.getElementById("theme-toggle").addEventListener("click", () => {
      choice = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      try { localStorage.setItem("semesterly-theme", choice); } catch {}
      apply();
    });
  });
})();
