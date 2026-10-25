// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function seed() {
  return renderApp("/", {}, fake => {
    const workspace = fake.addWorkspace("History");
    for (let i = 0; i < 25; i++) fake.learning.addAttempt(workspace.id, { prompt: `Saved question ${i}`, answer: `Answer ${i}` });
    return `/workspaces/${workspace.id}/practice`;
  });
}
it("filters and expands only loaded attempts without another history read", async () => {
  const { fake } = seed(); const user = userEvent.setup();
  const history = within(await screen.findByRole("region", { name: "Attempts" }));
  const filter = await history.findByRole("searchbox", { name: "Find loaded attempts" });
  expect(history.getAllByRole("article")).toHaveLength(20);
  const reads = fake.requests("GET", "/workspaces/w1/attempts").length;
  await user.click(history.getByRole("button", { name: "Show more loaded attempts" }));
  expect(history.getAllByRole("article")).toHaveLength(25);
  await user.type(filter, "Saved question 24");
  expect(history.getAllByRole("article")).toHaveLength(1);
  expect(history.getByText("Showing 1 of 1 matching attempts · 25 loaded.")).toBeTruthy();
  expect(fake.requests("GET", "/workspaces/w1/attempts")).toHaveLength(reads);
});
it("retains an open improved answer while its attempt is filtered out", async () => {
  seed(); const user = userEvent.setup();
  const history = within(await screen.findByRole("region", { name: "Attempts" }));
  const filter = await history.findByRole("searchbox", { name: "Find loaded attempts" });
  const first = within(history.getAllByRole("article")[0]);
  await user.click(first.getByRole("button", { name: "Improve this answer" }));
  const answer = first.getByRole("textbox", { name: "Your improved answer" });
  await user.clear(answer); await user.type(answer, "Keep my unfinished reasoning");
  await user.type(filter, "no matching attempt");
  expect(history.queryByRole("article")).toBeNull();
  await user.clear(filter);
  expect(history.getByRole("textbox", { name: "Your improved answer" })).toBe(answer);
  expect((answer as HTMLTextAreaElement).value).toBe("Keep my unfinished reasoning");
});
