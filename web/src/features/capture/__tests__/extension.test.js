// @vitest-environment jsdom
// The Chrome extension's shared code (extension/lib.js), tested without Chrome.
import { afterEach, describe, expect, it, vi } from "vitest";
import { call, capturable, grabPage, normaliseApp, originPattern, saveCapture } from "../../../../../extension/lib.js";

afterEach(() => { document.body.innerHTML = ""; vi.unstubAllGlobals(); });

describe("the capture extension", () => {
  it("reads the article text, or only the selection when there is one", () => {
    document.title = "Raft";
    document.body.innerHTML = "<nav>Menu</nav><article><p>Leaders need a majority.</p></article>";
    Object.defineProperty(HTMLElement.prototype, "innerText", { configurable: true, get() { return this.textContent; } });
    vi.stubGlobal("getSelection", () => "");
    expect(grabPage()).toMatchObject({ title: "Raft", text: "Leaders need a majority.", selection: false });
    vi.stubGlobal("getSelection", () => "  a majority ");
    expect(grabPage()).toMatchObject({ text: "a majority", selection: true });
  });

  it("sends the article as HTML from Defuddle, and a selection with its own markup", () => {
    document.title = "Raft";
    document.body.innerHTML = "<nav>Menu</nav><article><h2>Votes</h2><p>Leaders need a majority.</p></article>";
    Object.defineProperty(HTMLElement.prototype, "innerText", { configurable: true, get() { return this.textContent; } });
    vi.stubGlobal("getSelection", () => "");
    vi.stubGlobal("Defuddle", class {
      constructor(doc) { this.doc = doc; }
      parse() { return { content: this.doc.querySelector("article").innerHTML, author: "Ongaro" }; }
    });
    expect(grabPage()).toMatchObject({ html: "<h2>Votes</h2><p>Leaders need a majority.</p>", meta: { author: "Ongaro" } });
    const range = document.createRange();
    range.selectNode(document.querySelector("h2"));
    vi.stubGlobal("getSelection", () => ({ toString: () => "Votes", rangeCount: 1, getRangeAt: () => range }));
    expect(grabPage()).toMatchObject({ text: "Votes", html: "<h2>Votes</h2>", selection: true });
  });

  it("is self-contained, so Chrome can run it inside the page", () => {
    // chrome.scripting serialises the function: it may not use anything from its module.
    const source = grabPage.toString();
    for (const name of ["MAX_TEXT", "DEFUDDLE", "call(", "normaliseApp", "chrome."]) expect(source).not.toContain(name);
  });

  it("checks addresses and pages", () => {
    expect(normaliseApp(" http://127.0.0.1:8000/settings ")).toBe("http://127.0.0.1:8000");
    expect(normaliseApp("javascript:alert(1)")).toBeNull();
    expect(originPattern("https://mac.tail12.ts.net")).toBe("https://mac.tail12.ts.net/*");
    expect(capturable("chrome://settings")).toBe(false);
    expect(capturable("https://example.org")).toBe(true);
  });

  it("sends the key as a bearer header and never cookies", async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ source_id: "s1" }), { status: 201 }));
    const page = { url: "https://a.example", title: "A", text: "Body", selection: false };
    await saveCapture("http://127.0.0.1:8000", "key-1", page, "w1", "r1", fetchImpl);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8000/api/v1/capture");
    expect(init.credentials).toBe("omit");
    expect(init.headers).toMatchObject({ Authorization: "Bearer key-1", "X-Assistant-Request": "1" });
    expect(JSON.parse(init.body)).toEqual({ workspace_id: "w1", url: "https://a.example", title: "A", text: "Body", selection: false, request_id: "r1" });
  });

  it("asks for notes only when the owner chose Save and make notes", async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ source_id: "s1" }), { status: 201 }));
    const page = { url: "https://a.example", title: "A", text: "Body", selection: false };
    await saveCapture("http://127.0.0.1:8000", "key-1", page, "w1", "r1", fetchImpl, { makeNotes: true });
    expect(JSON.parse(fetchImpl.mock.calls[0][1].body).make_notes).toBe(true);
  });

  it("explains a revoked key and an app that isn't running", async () => {
    const revoked = vi.fn(async () => new Response("{}", { status: 401 }));
    await expect(call("http://x.test", "k", "GET", "/capture/workspaces", undefined, revoked)).rejects.toMatchObject({ code: "unauthenticated" });
    const down = vi.fn(async () => { throw new TypeError("Failed to fetch"); });
    await expect(call("http://x.test", "k", "GET", "/capture/workspaces", undefined, down)).rejects.toMatchObject({ code: "unreachable" });
  });
});
