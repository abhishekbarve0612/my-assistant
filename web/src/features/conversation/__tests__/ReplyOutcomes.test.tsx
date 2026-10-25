// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";
import { applyEvent, fromMessage } from "../useTurns";
import { ConversationView } from "../ConversationView";
import { FakeServer } from "../../../api/fake";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("shows the backend's confirmed action summary in saved reply history", async () => {
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.messages.push({ id: "reply-saved", thread_id: thread.id, role: "assistant", text: "I've prepared that.", created_at: "2026-10-24T10:00:00Z", turn_id: "turn-saved", state: "complete", actions: ["Set a reminder: Revise BFS"] });
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await screen.findByText("Set a reminder: Revise BFS");
  expect(screen.getByText("I've prepared that.")).toBeTruthy();
});

it("carries the exact returned limit reason through terminal state", () => {
  const item = fromMessage({ id: "m", role: "assistant", text: "First part", state: "complete", created_at: "2026-10-24T10:00:00Z", turn_id: "t" });
  const ended = applyEvent(item, { turn_id: "t", seq: 3, type: "completed", payload: { message_id: "m", text: "First part", cost: { status: "demo", microusd: 0 }, limited_by: "length" } });
  expect(ended.limitedBy).toBe("length");
  expect(ended.text).toBe("First part");
});

it("withholds saved assessment actions in an interview unless the session explicitly reveals them", async () => {
  const fake = new FakeServer(); const { thread } = seedThread(fake); thread.role = "interviewer";
  fake.messages.push({ id: "assessment", thread_id: thread.id, role: "assistant", text: "What would you try next?", created_at: "2026-10-24T10:00:00Z", turn_id: "t", state: "complete", actions: ["Flag: missed the key edge case"] });
  vi.stubGlobal("fetch", fake.fetch);
  render(<ConversationView thread={thread} providerMode="demo" />);
  await screen.findByText("What would you try next?");
  expect(screen.queryByText("Flag: missed the key edge case")).toBeNull();
});
