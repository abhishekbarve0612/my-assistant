// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer } from "../../../api/fake";
import { useTurns } from "../useTurns";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("keeps an uncertain send request ID across navigation before a deliberate retry", async () => {
  const fake = new FakeServer({ replies: "auto" });
  const workspace = fake.addWorkspace("Study");
  const thread = fake.addThread(workspace.id, "My question");
  vi.stubGlobal("fetch", fake.fetch);
  fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  const first = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(first.result.current.items).not.toBeNull());
  await act(async () => { expect(await first.result.current.send("An uncertain question", "tutor")).toBe(false); });
  const originalId = fake.requests("POST", "/threads/")[0].body!.request_id;
  first.unmount();
  const second = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(second.result.current.items).not.toBeNull());
  await act(async () => { expect(await second.result.current.send("An uncertain question", "tutor")).toBe(true); });
  expect(fake.requests("POST", "/threads/").map(r => r.body!.request_id)).toEqual([originalId, originalId, originalId]);
});

it("keeps the original request and role until an unconfirmed send is resolved", async () => {
  const fake = new FakeServer({ replies: "auto" });
  const workspace = fake.addWorkspace("Study");
  const thread = fake.addThread(workspace.id, "Retry safety");
  vi.stubGlobal("fetch", fake.fetch);
  fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  const hook = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(hook.result.current.items).not.toBeNull());
  await act(async () => { await hook.result.current.send("Original", "tutor"); });
  await act(async () => { expect(await hook.result.current.send("New question", "coach")).toBe(false); });
  expect(fake.requests("POST", "/threads/")).toHaveLength(2);
  expect(hook.result.current.notice?.pending).toMatchObject({ text: "Original", role: "tutor" });
});

it("admits only one synchronous send", async () => {
  const fake = new FakeServer({ replies: "auto" });
  const workspace = fake.addWorkspace("Study");
  const thread = fake.addThread(workspace.id, "Double send");
  vi.stubGlobal("fetch", fake.fetch);
  const hook = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(hook.result.current.items).not.toBeNull());
  await act(async () => {
    expect(await Promise.all([
      hook.result.current.send("Once", "tutor"), hook.result.current.send("Once", "tutor"),
    ])).toEqual([true, false]);
  });
  expect(fake.requests("POST", "/threads/")).toHaveLength(1);
});


it("preserves spoken timing and rehearsal identity on an explicit retry after remount", async () => {
  const fake = new FakeServer({ replies: "manual" });
  const thread = fake.addThread(fake.addWorkspace("Speech").id, "Retry speech");
  vi.stubGlobal("fetch", fake.fetch);
  fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  const first = renderHook(() => useTurns(thread.id, 3));
  await waitFor(() => expect(first.result.current.items).not.toBeNull());
  await act(async () => { expect(await first.result.current.send("Spoken retry", "tutor", true, 1.5)).toBe(false); });
  const original = fake.requests("POST", "/threads/")[0].body!;
  first.unmount();
  const second = renderHook(() => useTurns(thread.id, 4));
  await waitFor(() => expect(second.result.current.items).not.toBeNull());
  await act(async () => { await second.result.current.send("Spoken retry", "tutor"); });
  const retried = fake.requests("POST", "/threads/").at(-1)!.body!;
  expect(retried).toMatchObject({ request_id: original.request_id, spoken: true, spoken_seconds: 1.5, rehearsal_expected_revision: 3 });
});

it("refuses replacement after a stop acknowledgement without terminal confirmation", async () => {
  const fake = new FakeServer({ replies: "manual" });
  const thread = fake.addThread(fake.addWorkspace("Speech").id, "Stop timeout");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => String(input).endsWith("/stop")
    ? new Response('{"ok":true}', { headers: { "Content-Type": "application/json" } }) : fake.fetch(input, init));
  const hook = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(hook.result.current.items).not.toBeNull());
  await act(async () => { await hook.result.current.send("First", "tutor", true); });
  vi.useFakeTimers();
  try {
    let confirmed = true;
    await act(async () => {
      const stopping = hook.result.current.stop();
      await vi.advanceTimersByTimeAsync(5001);
      confirmed = await stopping;
    });
    expect(confirmed).toBe(false);
    expect(hook.result.current.notice?.message).toContain("Couldn't confirm");
    await act(async () => { expect(await hook.result.current.send("Replacement", "tutor", true)).toBe(false); });
    expect(fake.requests("POST", "/threads/")).toHaveLength(1);
  } finally { vi.useRealTimers(); }
});


it("persists microphone draft recovery across repeated uncertain retries and remount", async () => {
  const fake = new FakeServer({ replies: "manual" });
  const thread = fake.addThread(fake.addWorkspace("Speech").id, "Microphone retry");
  vi.stubGlobal("fetch", fake.fetch);
  for (let i = 0; i < 4; i++) fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
  const first = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(first.result.current.items).not.toBeNull());
  await act(async () => { await first.result.current.send("Transcript", "tutor", true, 1); });
  act(() => first.result.current.recordDraftRecovery("Transcript", "Original", "Original Transcript"));
  await act(async () => { await first.result.current.send("Transcript", "tutor"); });
  first.unmount();
  const second = renderHook(() => useTurns(thread.id));
  await waitFor(() => expect(second.result.current.items).not.toBeNull());
  expect(second.result.current.notice?.pending).toMatchObject({ spoken: true, recoveredDraft: { before: "Original", after: "Original Transcript" } });
});
