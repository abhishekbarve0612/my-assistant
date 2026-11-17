// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("shows the last session's recap on Today until it is put away", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/today", {}, (fake) => {
    const workspace = fake.addWorkspace("Spring Boot prep");
    fake.learning.recap = {
      id: "r1", workspace_id: workspace.id, subject: "Spring Boot prep", started_at: "2026-10-22T08:00:00Z", ended_at: "2026-10-22T08:35:00Z",
      minutes: 35, asked: 9, topics: ["Transactions"], drill: { correct: 4, partly: 1, wrong: 1 }, reviewed: 0, warm_up_added: 2,
      headline: "35 minutes: you asked 9 questions and drilled 6 (4 right). 2 missed questions are in your next warm-up.",
      next_step: "Try REQUIRES_NEW with a checked exception",
    };
  });
  const recap = await screen.findByRole("complementary", { name: "Last session" });
  expect(within(recap).getByText(/Spring Boot prep/)).toBeTruthy();
  expect(within(recap).getByText(/2 missed questions are in your next warm-up/)).toBeTruthy();
  expect(within(recap).getByText(/Next time: Try REQUIRES_NEW/)).toBeTruthy();
  await user.click(within(recap).getByRole("button", { name: "Put the recap away" }));
  expect(screen.queryByRole("complementary", { name: "Last session" })).toBeNull();
  await waitFor(() => expect(fake.learning.recap).toBeNull());
});
