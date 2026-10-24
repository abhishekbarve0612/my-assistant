// Runs before the application stylesheet to restore the device's desk without a light flash.
(() => {
  let saved;
  try { saved = JSON.parse(localStorage.getItem("assistant:appearance:v1") || "null"); } catch { /* Device storage is optional. */ }
  const themes = ["desk", "vellum", "cobalt", "brutal", "grid", "studio", "atelier", "garden"];
  const theme = themes.includes(saved?.theme) ? saved.theme : "desk";
  const mode = ["light", "dark", "system"].includes(saved?.mode) ? saved.mode : "system";
  const dark = mode === "dark" || (mode === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.skin = theme;
  document.documentElement.dataset.mode = dark ? "dark" : "light";
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
})();
