// The right-click menu: save the selected text straight to the workspace used last.
import { capturable, grabPage, loadSettings, newRequestId, saveCapture } from "./lib.js";

const MENU = "save-selection";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: MENU, title: "Save selection to assistant", contexts: ["selection"] });
});

async function flash(tabId, text, color, title) {
  await chrome.action.setBadgeBackgroundColor({ tabId, color });
  await chrome.action.setBadgeText({ tabId, text });
  await chrome.action.setTitle({ tabId, title });
  setTimeout(() => chrome.action.setBadgeText({ tabId, text: "" }).catch(() => {}), 4000);
}

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== MENU || !tab?.id) return;
  const settings = await loadSettings();
  if (!settings.key || !settings.workspaceId) {
    await flash(tab.id, "!", "#9f4138", "Open the extension once to choose a workspace.");
    return;
  }
  try {
    if (!capturable(tab.url)) throw new Error("This page can't be captured.");
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: grabPage });
    const page = result.selection ? result : { ...result, text: info.selectionText || "", selection: true };
    if (!page.text.trim()) throw new Error("Nothing selected.");
    await saveCapture(settings.app, settings.key, page, settings.workspaceId, newRequestId());
    await flash(tab.id, "✓", "#687d3d", "Saved to assistant.");
  } catch (failure) {
    await flash(tab.id, "!", "#9f4138", failure.message || "Couldn't save.");
  }
});
