import { listWorkspaces, loadSettings, normaliseApp, originPattern, saveSettings } from "./lib.js";

const form = document.getElementById("form");
const app = document.getElementById("app");
const key = document.getElementById("key");
const status = document.getElementById("status");
const say = (text, error = false) => { status.textContent = text; status.className = error ? "status error" : "status"; };

const settings = await loadSettings();
app.value = settings.app;
key.value = settings.key;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const origin = normaliseApp(app.value);
  if (!origin) { say("Enter the assistant's address, like http://127.0.0.1:8000.", true); return; }
  // Chrome asks once before the extension may talk to an address other than this Mac.
  const allowed = await chrome.permissions.request({ origins: [originPattern(origin)] }).catch(() => false);
  if (!allowed) { say("Chrome needs your permission to reach that address.", true); return; }
  say("Checking…");
  try {
    const workspaces = await listWorkspaces(origin, key.value.trim());
    await saveSettings({ app: origin, key: key.value.trim() });
    say(`Connected. ${workspaces.length} workspace${workspaces.length === 1 ? "" : "s"} to save into.`);
  } catch (failure) {
    say(failure.message, true);
  }
});

document.getElementById("forget").addEventListener("click", async () => {
  await chrome.storage.local.remove(["key", "workspaceId"]);
  key.value = "";
  say("Key forgotten. Revoke it in the assistant's Settings too.");
});
