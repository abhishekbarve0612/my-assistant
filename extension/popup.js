import { CaptureError, capturable, grabPage, listWorkspaces, loadSettings, newRequestId, saveCapture, saveSettings } from "./lib.js";

const root = document.getElementById("app");
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
};
const show = (...nodes) => root.replaceChildren(...nodes);
const openOptions = () => el("button", { type: "button", className: "secondary", textContent: "Open options", onclick: () => chrome.runtime.openOptionsPage() });

async function main() {
  const settings = await loadSettings();
  if (!settings.key) {
    show(el("p", { textContent: "Connect the extension to your assistant first." }), openOptions());
    return;
  }
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id || !capturable(tab.url)) {
    show(el("p", { textContent: "This page can't be captured. Try an ordinary web page." }));
    return;
  }
  let page;
  try {
    [{ result: page }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: grabPage });
  } catch {
    show(el("p", { textContent: "Chrome didn't let the extension read this page." }));
    return;
  }
  if (!page.text.trim()) {
    show(el("p", { textContent: "There's no text on this page to save." }));
    return;
  }
  let workspaces;
  try {
    workspaces = await listWorkspaces(settings.app, settings.key);
  } catch (failure) {
    show(el("p", { className: "error", textContent: failure.message }), failure.code === "unauthenticated" ? openOptions() : null);
    return;
  }
  if (!workspaces.length) {
    show(el("p", { textContent: "Make a workspace in the assistant first." }));
    return;
  }

  const select = el("select", { id: "workspace" }, ...workspaces.map((w) => el("option", { value: w.id, textContent: w.title })));
  if (workspaces.some((w) => w.id === settings.workspaceId)) select.value = settings.workspaceId;
  const status = el("p", { className: "status", role: "status" });
  const requestId = newRequestId(); // the same id on a retry, so it never saves twice
  const save = el("button", { type: "submit", textContent: "Save" });
  const form = el("form", {},
    el("h1", { textContent: page.title || page.url }),
    el("p", { className: "muted url", textContent: page.url }),
    el("p", { className: "muted", textContent: page.selection ? "Your selection" : `The page's text (${page.text.length.toLocaleString()} characters)` }),
    el("blockquote", { textContent: page.text.slice(0, 600) + (page.text.length > 600 ? "…" : "") }),
    el("label", { htmlFor: "workspace", textContent: "Save to" }), select,
    el("div", { className: "actions" }, save), status,
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true; status.textContent = "Saving…"; status.className = "status";
    try {
      await saveCapture(settings.app, settings.key, page, select.value, requestId);
      await saveSettings({ workspaceId: select.value });
      status.textContent = "Saved as a source.";
      setTimeout(() => window.close(), 1200);
    } catch (failure) {
      status.textContent = failure instanceof CaptureError ? failure.message : "Couldn't save.";
      status.className = "status error";
      save.disabled = false;
    }
  });
  show(form);
}

void main();
