// @ts-check
// Calls to the assistant on this Mac. Every call carries the editor's key as a bearer header
// (never a cookie) and the header the app requires on changes.
"use strict";

const DEFAULT_APP = "http://127.0.0.1:8000";

class AppError extends Error {
  constructor(message, status, code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function newRequestId() {
  return `ide-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/** The app's origin, or null for anything that isn't an http(s) address. */
function normaliseApp(value) {
  try {
    const url = new URL(String(value || DEFAULT_APP).trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.origin;
  } catch {
    return null;
  }
}

class Client {
  /** @param {{ app: string, key?: string | null, fetch?: typeof fetch }} options */
  constructor(options) {
    this.app = normaliseApp(options.app) || DEFAULT_APP;
    this.key = options.key || null;
    this.fetch = options.fetch || globalThis.fetch;
  }

  async call(method, path, body) {
    const headers = { "X-Assistant-Request": "1", Accept: "application/json" };
    if (this.key) headers.Authorization = `Bearer ${this.key}`;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    let response;
    try {
      response = await this.fetch(`${this.app}/api/v1${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit",
      });
    } catch {
      throw new AppError("The assistant isn't running on this Mac (or the address is wrong).", 0, "offline");
    }
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    if (!response.ok) {
      const message = (data && (data.message || (data.detail && JSON.stringify(data.detail)))) || `HTTP ${response.status}`;
      throw new AppError(message, response.status, data && data.code);
    }
    return data;
  }

  pair(code, editor) {
    return this.call("POST", "/ide/pair", { code, editor });
  }
  targets() {
    return this.call("GET", "/ide/targets");
  }
  link(body) {
    return this.call("POST", "/ide/links", { ...body, request_id: newRequestId() });
  }
  state(linkId) {
    return this.call("GET", `/ide/links/${linkId}/state`);
  }
  sync(linkId, body) {
    return this.call("POST", `/ide/links/${linkId}/sync`, body);
  }
  activity(linkId, body) {
    return this.call("POST", `/ide/links/${linkId}/activity`, body);
  }
  setState(linkId, action) {
    return this.call("POST", `/ide/links/${linkId}/${action}`);
  }
  check(linkId, body) {
    return this.call("POST", `/ide/links/${linkId}/checks`, { ...body, request_id: newRequestId() });
  }
  ask(linkId, body) {
    return this.call("POST", `/ide/links/${linkId}/messages`, { ...body, request_id: newRequestId() });
  }
  messages(linkId) {
    return this.call("GET", `/ide/links/${linkId}/messages`);
  }
  answerOffer(linkId, offerId, take) {
    return this.call("POST", `/ide/links/${linkId}/offers/${offerId}`, { take });
  }
  askNudge(linkId) {
    return this.call("POST", `/ide/links/${linkId}/nudges`);
  }

  /**
   * Follow a reply as it streams. Calls onEvent for each event; resolves after the last one.
   * @param {string} linkId
   * @param {string} turnId
   * @param {(event: any) => void} onEvent
   */
  async follow(linkId, turnId, onEvent) {
    const headers = { Accept: "text/event-stream" };
    if (this.key) headers.Authorization = `Bearer ${this.key}`;
    const response = await this.fetch(`${this.app}/api/v1/ide/links/${linkId}/turns/${turnId}/events`, {
      headers,
      credentials: "omit",
    });
    if (!response.ok || !response.body) throw new AppError(`HTTP ${response.status}`, response.status);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const data = frame.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
        if (data) onEvent(JSON.parse(data));
      }
    }
  }
}

module.exports = { Client, AppError, DEFAULT_APP, normaliseApp, newRequestId };
