// @vitest-environment jsdom
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { navigate } from "../../../router";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it.each([
  ["model_not_configured", "Choose a model", "settings-models", "Models"],
  ["provider_unavailable", "Review models", "settings-models", "Models"],
  ["budget_not_configured", "Review spending", "settings-spending", "Spending"],
] as const)("takes a chat paused by %s to the relevant setting and keeps the draft", async (code, label, anchor, heading) => {
  const user = userEvent.setup();
  let conversation = "";
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.failNext(`POST /threads/${thread.id}/turns`, { status: 409, code, message: "Replies need configuration." });
    conversation = `/workspaces/${workspace.id}/threads/${thread.id}`;
    return conversation;
  });
  await user.type(await screen.findByLabelText("Message"), "Keep my question");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await user.click(await screen.findByRole("link", { name: label }));
  const target = await screen.findByRole("heading", { name: heading, level: 2 });
  expect(window.location.hash).toBe(`#${anchor}`);
  await waitFor(() => expect(document.activeElement).toBe(target));
  // Returning to the conversation restores writing but never resends it.
  act(() => navigate(conversation));
  expect((await screen.findByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep my question");
  expect(fake.requests("POST", "/threads/")).toHaveLength(1);
});

it("focuses a bookmarked Settings section after app startup", async () => {
  renderApp("/settings#settings-memory-and-data");
  const target = await screen.findByRole("heading", { name: "Memory and data", level: 2 });
  await waitFor(() => expect(document.activeElement).toBe(target));
});

it("moves between section links on the same Settings page and follows back navigation", async () => {
  const user = userEvent.setup();
  renderApp("/settings#settings-models");
  const models = await screen.findByRole("heading", { name: "Models", level: 2 });
  await waitFor(() => expect(document.activeElement).toBe(models));
  const nav = screen.getByRole("navigation", { name: "Settings sections" });
  await user.click(within(nav).getByRole("link", { name: "Spending" }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Spending", level: 2 })));
  act(() => window.history.back());
  await waitFor(() => expect(document.activeElement).toBe(models));
  // Same pathname with no fragment must remove the old fragment.
  const main = screen.getByRole("main");
  main.scrollTop = 500;
  act(() => navigate("/settings"));
  expect(window.location.hash).toBe("");
  expect(document.activeElement).toBe(main);
  expect(main.scrollTop).toBe(0);
});

it("ignores malformed section fragments while keeping Settings usable", async () => {
  renderApp("/settings#%E0%A4%A");
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Models" }));
  expect(await screen.findByRole("combobox", { name: "Primary chat model" })).toBeTruthy();
});
