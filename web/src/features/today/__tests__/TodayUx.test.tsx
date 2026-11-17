// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";
import { sampleAction } from "../../../api/fake";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("names a failed suggestion read and recovers only through its retry", async () => {
  const { fake } = renderApp("/today", {}, fake => {
    const workspace = fake.addWorkspace("Systems");
    fake.actions.push(sampleAction({ id: "suggestion-a", workspace_id: workspace.id, state: "suggested", title: "Sketch the election" }));
  });
  // Failure is scoped to this read rather than unrelated action-list consumers.
  const fetch = fake.fetch;
  let fail = true;
  vi.stubGlobal("fetch", async (...args: Parameters<typeof fetch>) => {
    if (String(args[0]).includes("state=suggested") && fail) {
      return new Response(JSON.stringify({ error: { code: "offline", message: "Suggestion service unavailable" } }), { status: 503 });
    }
    return fetch(...args);
  });
  await screen.findByRole("button", { name: "Retry suggestions" });
  expect(screen.queryByRole("article", { name: "Sketch the election" })).toBeNull();
  fail = false;
  await userEvent.click(screen.getByRole("button", { name: "Retry suggestions" }));
  expect(await screen.findByRole("article", { name: "Sketch the election" })).toBeTruthy();
});

it("keeps other resume points available when one bookmark cannot be read", async () => {
  renderApp("/today", {}, fake => {
    const first = fake.addWorkspace("Systems");
    const second = fake.addWorkspace("Java");
    // Today's top card and the resume list each read the bookmark once.
    fake.failNext(`GET /workspaces/${first.id}/bookmark`, { status: 503 });
    fake.failNext(`GET /workspaces/${first.id}/bookmark`, { status: 503 });
    fake.learning.bookmarks.set(second.id, { workspace_id: second.id, next_step: "Explain immutability", resolved: [], difficulty: "", refs: [], revision: "b1", origin: "assistant", created_at: "2026-10-27T10:00:00Z" });
  });
  expect(await screen.findByRole("button", { name: "Retry resume for Systems" })).toBeTruthy();
  expect(await screen.findByRole("link", { name: "Continue in Java" })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Retry resume for Systems" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Retry resume for Systems" })).toBeNull());
  expect(screen.getByRole("region", { name: "Your workspaces" })).toBeTruthy();
});

it("focuses the matching suggestion and preserves an unrelated minutes edit after acceptance", async () => {
  const { fake } = renderApp("/today", {}, fake => {
    const first = fake.addWorkspace("Systems");
    const second = fake.addWorkspace("Java");
    fake.actions.push(sampleAction({ id: "suggestion-a", workspace_id: first.id, state: "suggested", title: "Sketch the election", minutes: 10 }));
    fake.actions.push(sampleAction({ id: "suggestion-b", workspace_id: second.id, state: "suggested", title: "Explain a record", minutes: 5 }));
  });
  const systems = await screen.findByRole("region", { name: "Systems" });
  const java = await screen.findByRole("region", { name: "Java" });
  await userEvent.click(await within(java).findByRole("button", { name: "Change" }));
  const minutes = within(java).getByRole("spinbutton", { name: "Minutes today" });
  await userEvent.clear(minutes);
  await userEvent.type(minutes, "17");
  await userEvent.click(await within(systems).findByRole("link", { name: "See suggestions" }));
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sketch the election" }));
  await userEvent.click(within(screen.getByRole("article", { name: "Sketch the election" })).getByRole("button", { name: "Accept" }));
  await waitFor(() => expect(fake.actions.find(a => a.id === "suggestion-a")?.state).toBe("accepted"));
  expect(within(java).getByRole("spinbutton", { name: "Minutes today" })).toBe(minutes);
  expect((minutes as HTMLInputElement).value).toBe("17");
  await waitFor(() => expect(within(systems).queryByRole("link", { name: "See suggestions" })).toBeNull());
  expect(await within(systems).findByRole("button", { name: "Fit into today" })).toBeTruthy();
  expect(within(systems).queryByRole("list", { name: "Plan for Systems" })).toBeNull();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Sketch the election" })));
});

it("does not promise a saved resume point when only workspace shortcuts exist", async () => {
  renderApp("/today", {}, fake => { fake.addWorkspace("Systems"); });
  await screen.findByRole("region", { name: "Your workspaces" });
  expect(screen.queryByRole("heading", { name: "Pick up where you left off" })).toBeNull();
});
