// @vitest-environment jsdom
import { StrictMode } from "react";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer } from "../../../api/fake";
import { startDsaSession } from "../../../api/dsa";
import { useDsaSession } from "../useDsaSession";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
async function seed() {
  const fake = new FakeServer(); const workspace = fake.addWorkspace("Algorithms"); const problem = fake.dsa.addProblem(); vi.stubGlobal("fetch", fake.fetch);
  const session = await startDsaSession({ workspace_id: workspace.id, problem_id: problem.id, mode: "tutor", style: "live", guidance: "ask_first", pen_paper: false, language: "java", request_id: "seed" });
  return { fake, session };
}

it("reconciles a committed note after its response is lost without reposting it", async () => {
  const { fake, session } = await seed();
  const { result } = renderHook(() => useDsaSession(session.thread_id, true));
  await waitFor(() => expect(result.current.session?.id).toBe(session.id));
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/notes") && init?.method === "POST") throw new TypeError("lost after save");
    return response;
  });
  let saved = false;
  await act(async () => { saved = await result.current.write("notes", { text: "A note worth retaining" }); });
  expect(saved).toBe(true);
  expect(result.current.session?.events.filter((e) => e.kind === "note")).toHaveLength(1);
  expect(fake.requests("POST", `/dsa/sessions/${session.id}/notes`)).toHaveLength(1);
});

it("requires a read and explicit acknowledgement when a write cannot be reconciled", async () => {
  const { fake, session } = await seed();
  const { result } = renderHook(() => useDsaSession(session.thread_id, true));
  await waitFor(() => expect(result.current.session?.id).toBe(session.id));
  fake.failNext(`POST /dsa/sessions/${session.id}/notes`, { network: true });
  await act(async () => { await result.current.write("notes", { text: "Still local" }); });
  expect(result.current.uncertain).toBe(true);
  expect(result.current.locked).toBe(true);
  expect(result.current.session?.events).toHaveLength(0);
  await act(async () => { await result.current.acknowledge(); });
  expect(result.current.uncertain).toBe(false);
  expect(fake.requests("POST", `/dsa/sessions/${session.id}/notes`)).toHaveLength(1);
});

it("treats an ordinary thread's domain not-found as no DSA panel", async () => {
  const fake = new FakeServer(); vi.stubGlobal("fetch", fake.fetch);
  const { result } = renderHook(() => useDsaSession("ordinary", true));
  await waitFor(() => expect(result.current.loading).toBe(false));
  expect(result.current.session).toBeNull(); expect(result.current.error).toBeNull();
});

it("locks stale practice context after a failed refresh until a fresh read succeeds", async () => {
  const { fake, session } = await seed();
  const { result } = renderHook(() => useDsaSession(session.thread_id, true));
  await waitFor(() => expect(result.current.session?.id).toBe(session.id));
  vi.stubGlobal("fetch", async () => { throw new TypeError("connection lost"); });
  await act(async () => { await result.current.refresh(); });
  expect(result.current.locked).toBe(true);
  let accepted = true;
  await act(async () => { accepted = await result.current.write("notes", { text: "Cannot save against stale status" }); });
  expect(accepted).toBe(false);
  expect(fake.requests("POST", `/dsa/sessions/${session.id}/notes`)).toHaveLength(0);
  vi.stubGlobal("fetch", fake.fetch);
  await act(async () => { await result.current.refresh(); });
  expect(result.current.locked).toBe(false);
});

it("finishes the initial read under Strict Mode after the first effect is cancelled", async () => {
 const {session}=await seed();
 const {result}=renderHook(()=>useDsaSession(session.thread_id,true),{wrapper:StrictMode});
 await waitFor(()=>expect(result.current.session?.id).toBe(session.id));
 expect(result.current.loading).toBe(false);
});
