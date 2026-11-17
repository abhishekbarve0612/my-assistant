// Runs before the application stylesheet to restore the device's style without a light flash.
(() => {
  let saved;
  try { saved = JSON.parse(localStorage.getItem("assistant:appearance:v1") || "null"); } catch { /* Device storage is optional. */ }
  const style = ["rooms", "companion", "desk"].includes(saved?.style) ? saved.style : "rooms";
  const mode = ["light", "dark", "system"].includes(saved?.mode) ? saved.mode : "system";
  const dark = mode === "dark" || (mode === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.skin = style;
  document.documentElement.dataset.mode = dark ? "dark" : "light";
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
})();
