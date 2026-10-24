// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { ApiError } from "./errors";
import { getDsaThreadSession, openDsaProblem, startDsaSession, writeDsaSession } from "./dsa";
import { FakeServer } from "./fake";

afterEach(() => vi.unstubAllGlobals());

it("keeps an HTTP-200 fetch refusal as ordered recovery choices", async () => {
  vi.stubGlobal("fetch", async () => Response.json({ found: false, failure: { reason: "blocked", message: "Blocked for now.", ways: [{ way: "paste", text: "Paste statement" }, { way: "memory", text: "Use memory" }], url: null, memory: null, suggestions: [] } }));
  const result = await openDsaProblem("485");
  expect(result.found).toBe(false);
  if (!result.found) expect(result.failure.ways.map((w) => w.way)).toEqual(["paste", "memory"]);
});

it("never automatically replays a DSA end or evidence write after a lost response", async () => {
  let calls = 0;
  vi.stubGlobal("fetch", async () => { calls++; throw new TypeError("connection lost"); });
  await expect(writeDsaSession("s/1", "end", { request_id: "original" })).rejects.toBeInstanceOf(ApiError);
  expect(calls).toBe(1);
  await expect(writeDsaSession("s/1", "notes", { text: "My notes" })).rejects.toBeInstanceOf(ApiError);
  expect(calls).toBe(2);
});

it("preserves start identity and encodes scoped session paths", async () => {
  const requests: { url: string; body: unknown; header: string | null }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    requests.push({ url, body: JSON.parse(String(init.body)), header: new Headers(init.headers).get("X-Assistant-Request") });
    return Response.json({ id: "s1", thread_id: "t1" });
  });
  const payload = { workspace_id: "w1", problem_id: "p1", mode: "tutor" as const, style: "live" as const, guidance: "ask_first" as const, pen_paper: false, language: "java" as const, request_id: "original" };
  await startDsaSession(payload);
  await writeDsaSession("s/1", "notes", { text: "note" });
  expect(requests).toEqual([
    { url: "/api/v1/dsa/sessions", body: payload, header: "1" },
    { url: "/api/v1/dsa/sessions/s%2F1/notes", body: { text: "note" }, header: "1" },
  ]);
});

it("shares DSA sessions and evidence with the canonical fake conversation", async () => {
  const fake = new FakeServer(); const workspace = fake.addWorkspace("DSA");
  vi.stubGlobal("fetch", fake.fetch);
  const opened = await openDsaProblem("485");
  expect(opened.found).toBe(true);
  if (!opened.found) throw new Error("Expected the saved fixture problem");
  const payload = { workspace_id: workspace.id, problem_id: opened.problem.id, mode: "tutor" as const, style: "live" as const, guidance: "ask_first" as const, pen_paper: true, language: "java" as const, request_id: "one-start" };
  const first = await startDsaSession(payload); const replay = await startDsaSession(payload);
  expect(replay.id).toBe(first.id);
  expect(fake.threads.find((thread) => thread.id === first.thread_id)?.role).toBe("dsa_tutor");
  const saved = await writeDsaSession(first.id, "notes", { text: "Check the empty case" });
  expect(saved.events.at(-1)?.detail).toBe("Check the empty case");
  expect((await getDsaThreadSession(first.thread_id)).id).toBe(first.id);
});
