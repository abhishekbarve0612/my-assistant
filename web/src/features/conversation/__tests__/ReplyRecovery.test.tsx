// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import App from "../../../App";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

async function failedReply() {
  const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const box = await screen.findByLabelText("Message");
  await user.type(box, "Let's start");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  act(() => fake.emit(fake.lastTurn()!.id, "error", { code: "provider_error", message: "The model could not reply.", retryable: true }));
  return { user, fake, box };
}

it("retries an accepted failed request without duplicating the user message or clearing a newer draft", async () => {
  const { user, fake, box } = await failedReply();
  await user.type(box, "A different thought");
  await user.click(await screen.findByRole("button", { name: "Retry reply" }));
  await waitFor(() => expect(fake.turns.size).toBe(2));
  expect(fake.messages.filter(item => item.role === "user")).toHaveLength(1);
  expect((box as HTMLTextAreaElement).value).toBe("A different thought");
  expect(fake.requests("POST", "/threads/")).toHaveLength(1);
  expect(fake.requests("POST", "/turns/")).toHaveLength(1);
});

it("restores failure recovery after loading saved history", async () => {
  const { user, fake } = await failedReply();
  await screen.findByRole("button", { name: "Retry reply" });
  cleanup();
  render(<App />);
  await screen.findByText("The model could not reply.");
  await user.click(await screen.findByRole("button", { name: "Retry reply" }));
  await waitFor(() => expect(fake.turns.size).toBe(2));
  expect(fake.messages.filter(item => item.role === "user")).toHaveLength(1);
});

it("checks an uncertain recovery with the same request identity after a refresh", async () => {
  const { user, fake } = await failedReply();
  const fetch = fake.fetch;
  const ids: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const result = await fetch(input, init);
    if (String(input).endsWith("/recover")) {
      ids.push(JSON.parse(String(init?.body)).request_id);
      if (ids.length <= 2) throw new TypeError("Connection lost after acceptance");
    }
    return result;
  });
  await user.click(await screen.findByRole("button", { name: "Retry reply" }));
  await screen.findByRole("button", { name: "Check reply recovery" });
  cleanup(); render(<App />);
  await user.click(await screen.findByRole("button", { name: "Check reply recovery" }));
  await waitFor(() => expect(ids).toHaveLength(3));
  expect(new Set(ids).size).toBe(1);
  expect(fake.turns.size).toBe(2);
  expect(fake.messages.filter(item => item.role === "user")).toHaveLength(1);
});

it("offers Continue reply for saved partial output", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "user", "Explain this");
    Object.assign(fake.addMessage(thread.id, "assistant", "The first part", "tutor"), {
      turn_id: "limited-turn", state: "partial", turn_state: "stopped", recovery: { turn_id: "limited-turn", mode: "continue" },
    });
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await screen.findByText("The first part");
  const button = await screen.findByRole("button", { name: "Continue reply" });
  fake.failNext("POST /turns/limited-turn/recover", { status: 409, message: "This reply changed; reload the conversation." });
  await user.click(button);
  await screen.findByText("This reply changed; reload the conversation.");
  expect(screen.getByText("The first part")).toBeTruthy();
  expect(fake.messages.filter(item => item.role === "user")).toHaveLength(1);
});

it("keeps retry available after a spending issue is corrected", async () => {
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    Object.assign(fake.addMessage(thread.id, "assistant", "", "tutor"), {
      turn_id: "budget-turn", state: "partial", turn_state: "failed",
      error: { code: "budget_exceeded", message: "The spending limit was reached.", retryable: false },
      recovery: { turn_id: "budget-turn", mode: "retry" },
    });
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await screen.findByRole("link", { name: "Review spending" });
  expect(screen.getByRole("button", { name: "Retry reply" })).toBeTruthy();
});

it("checking a finished recovery keeps a newer turn streaming in chronological order", async () => {
  const { user, fake } = await failedReply();
  let lost = 0;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const result = await fake.fetch(input, init);
    if (String(input).endsWith("/recover") && lost++ < 2) throw new TypeError("Lost receipt");
    return result;
  });
  await user.click(await screen.findByRole("button", { name: "Retry reply" }));
  await screen.findByRole("button", { name: "Check reply recovery" });
  const recovered = fake.lastTurn()!;
  act(() => fake.emit(recovered.id, "completed", { text: "Recovered answer", message_id: "recovered-message" }));
  await fake.fetch(`/api/v1/threads/${recovered.threadId}/turns`, { method: "POST", headers: { "X-Assistant-Request": "1" }, body: JSON.stringify({ text: "New question from another tab", role: "tutor", request_id: "newer-turn" }) });
  const newer = fake.lastTurn()!;
  cleanup(); render(<App />);
  await waitFor(() => expect(newer.listeners.size).toBe(1));
  await user.click(await screen.findByRole("button", { name: "Check reply recovery" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Check reply recovery" })).toBeNull());
  act(() => fake.emit(newer.id, "text_delta", { text: "Still answering the new question" }));
  await screen.findByText("Still answering the new question");
  expect(screen.getByRole("button", { name: "Stop" })).toBeTruthy();
  const text = screen.getByRole("log").textContent!;
  expect(text.indexOf("Recovered answer")).toBeLessThan(text.indexOf("New question from another tab"));
});
