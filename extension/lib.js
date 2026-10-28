// Shared by the pop-up, the options page and the background worker. Plain browser
// JavaScript, no build step. The capture key is a bearer token for two calls only (list
// workspaces, save a capture); requests never carry cookies.

export const MAX_TEXT = 2_000_000;
export const DEFAULT_APP = "http://127.0.0.1:8000";

/** Defuddle (MIT, vendor/defuddle.js) is injected before grabPage, which uses its global. */
export const DEFUDDLE = "vendor/defuddle.js";

/**
 * Read the page in the tab. Runs inside the page (chrome.scripting serialises it), so it must
 * not use anything from this module. It reads what you see, so signed-in pages work too: the
 * selection if there is one, otherwise the article, main area or body text. Alongside the
 * text it sends the same part as HTML (the selection's own markup, or the article Defuddle
 * finds), so headings, lists, code and tables survive. Nothing else.
 */
export function grabPage() {
  const MAX = 2_000_000;
  const selection = globalThis.getSelection?.();
  const selected = String(selection || "").trim();
  let html = "";
  let meta = {};
  if (selected && selection.rangeCount) {
    const box = document.createElement("div");
    for (let i = 0; i < selection.rangeCount; i += 1) box.appendChild(selection.getRangeAt(i).cloneContents());
    html = box.innerHTML;
  } else if (typeof globalThis.Defuddle === "function") {
    try {
      const found = new globalThis.Defuddle(document.cloneNode(true), { url: location.href }).parse();
      html = found.content || "";
      meta = { author: found.author || "", published: found.published || "", site: found.site || "" };
    } catch {
      html = "";
    }
  }
  const root = document.querySelector("article") || document.querySelector("main") || document.body;
  const text = selected || (root ? root.innerText : "") || "";
  return {
    url: location.href,
    title: document.title,
    text: text.slice(0, MAX),
    html: html.length <= MAX ? html : "",
    meta,
    selection: !!selected,
  };
}

/** Run grabPage in a tab, with Defuddle loaded first (a page that refuses it still works). */
export async function readTab(tabId) {
  try {
    await chrome.scripting.executeScript({ target: { tabId }, files: [DEFUDDLE] });
  } catch { /* the plain text still comes through */ }
  const [{ result }] = await chrome.scripting.executeScript({ target: { tabId }, func: grabPage });
  return result;
}

/** The app's address as an origin, or null when it isn't an http(s) address. */
export function normaliseApp(value) {
  try {
    const url = new URL(String(value).trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.origin;
  } catch {
    return null;
  }
}

/** The host permission pattern Chrome needs to reach the app. */
export function originPattern(origin) {
  const url = new URL(origin);
  return `${url.protocol}//${url.hostname}/*`;
}

/** A page the extension can capture: only ordinary web pages. */
export function capturable(url) {
  return /^https?:\/\//.test(url || "");
}

export function newRequestId() {
  return `ext-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export class CaptureError extends Error {
  constructor(message, code) {
    super(message);
    this.code = code;
  }
}

/** One call to the app with the capture key. 401 means the key was revoked. */
export async function call(app, key, method, path, body, fetchImpl = globalThis.fetch) {
  let response;
  try {
    response = await fetchImpl(`${app}/api/v1${path}`, {
      method,
      credentials: "omit",
      headers: {
        Authorization: `Bearer ${key}`,
        "X-Assistant-Request": "1",
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new CaptureError("Can't reach the assistant. Is it running?", "unreachable");
  }
  let data = null;
  try { data = await response.json(); } catch { /* an empty or broken answer */ }
  if (response.status === 401) throw new CaptureError("This capture key was revoked. Paste a new one in the extension's options.", "unauthenticated");
  if (!response.ok) throw new CaptureError(data?.error?.message || `The assistant answered ${response.status}.`, data?.error?.code || "failed");
  return data;
}

export const listWorkspaces = (app, key, fetchImpl) => call(app, key, "GET", "/capture/workspaces", undefined, fetchImpl);

export function saveCapture(app, key, page, workspaceId, requestId, fetchImpl, { makeNotes = false } = {}) {
  return call(app, key, "POST", "/capture", {
    workspace_id: workspaceId,
    url: page.url,
    title: (page.title || "").slice(0, 1000),
    text: page.text,
    ...(page.html ? { html: page.html } : {}),
    ...(page.meta && Object.keys(page.meta).length ? { meta: page.meta } : {}),
    selection: !!page.selection,
    ...(makeNotes ? { make_notes: true } : {}),
    request_id: requestId,
  }, fetchImpl);
}

// Settings kept by Chrome for this extension only.
export async function loadSettings() {
  const stored = await chrome.storage.local.get(["app", "key", "workspaceId"]);
  return { app: stored.app || DEFAULT_APP, key: stored.key || "", workspaceId: stored.workspaceId || "" };
}

export const saveSettings = (changes) => chrome.storage.local.set(changes);
