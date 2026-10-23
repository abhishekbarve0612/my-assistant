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
