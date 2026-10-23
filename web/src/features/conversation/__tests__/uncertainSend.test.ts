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
