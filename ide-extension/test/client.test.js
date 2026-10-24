"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { Client, normaliseApp } = require("../lib/client");

function fakeFetch(responses) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url, init });
    const next = responses.shift();
    return {
      ok: next.status < 400,
      status: next.status,
      text: async () => JSON.stringify(next.body),
      body: next.stream,
    };
  };
  fn.calls = calls;
  return fn;
}

test("calls carry the key as a bearer header and never cookies", async () => {
  const fetch = fakeFetch([{ status: 200, body: { stored: [] } }]);
  const client = new Client({ app: "http://127.0.0.1:8000/", key: "k1", fetch });
  await client.sync("L1", { files: [] });
  const [{ url, init }] = fetch.calls;
  assert.equal(url, "http://127.0.0.1:8000/api/v1/ide/links/L1/sync");
  assert.equal(init.headers.Authorization, "Bearer k1");
  assert.equal(init.headers["X-Assistant-Request"], "1");
  assert.equal(init.credentials, "omit");
});

test("errors come back with the app's message", async () => {
  const fetch = fakeFetch([{ status: 401, body: { code: "unauthenticated", message: "This editor was unpaired." } }]);
  const client = new Client({ app: "http://127.0.0.1:8000", key: "k1", fetch });
  await assert.rejects(client.targets(), (e) => e.status === 401 && e.message === "This editor was unpaired.");
});

test("an app that isn't running reads as offline", async () => {
  const client = new Client({ app: "http://127.0.0.1:8000", fetch: async () => { throw new TypeError("fetch failed"); } });
  await assert.rejects(client.targets(), (e) => e.code === "offline");
});

test("a streamed reply is read event by event", async () => {
  const frames = [
    'id: 1\nevent: accepted\ndata: {"seq":1,"type":"accepted","payload":{}}\n\n',
    'id: 2\nevent: text_delta\ndata: {"seq":2,"type":"text_delta","payload":{"text":"Hel',
    'lo"}}\n\nid: 3\nevent: completed\ndata: {"seq":3,"type":"completed","payload":{}}\n\n',
  ];
  const encoder = new TextEncoder();
  const stream = new ReadableStream({ start(c) { for (const f of frames) c.enqueue(encoder.encode(f)); c.close(); } });
  const fetch = fakeFetch([{ status: 200, body: null, stream }]);
  const client = new Client({ app: "http://127.0.0.1:8000", key: "k", fetch });
  const seen = [];
  await client.follow("L1", "T1", (e) => seen.push(e.type === "text_delta" ? e.payload.text : e.type));
  assert.deepEqual(seen, ["accepted", "Hello", "completed"]);
});

test("only http(s) addresses are used", () => {
  assert.equal(normaliseApp("http://127.0.0.1:8000/x"), "http://127.0.0.1:8000");
  assert.equal(normaliseApp("file:///etc"), null);
});
