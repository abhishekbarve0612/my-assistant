// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Life");
  const goal = fake.learning.addGoal(workspace.id, "Walk daily", true);
  fake.learning.addGoal(workspace.id, "Finish the Raft paper", false);
  fake.learning.practices.push({ id: "pr1", goal_id: goal.id, title: "Walk 20 minutes", minutes: 20, smaller_version: "Walk to the corner and back", smaller_minutes: 5, state: "active", created_at: "2026-10-20T04:00:00Z" });
  return "/me";
}

describe("Me", () => {
  it("pauses a personal goal in one action", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, seed);
    const goals = await screen.findByRole("region", { name: "Personal goals" });
    const goal = await within(goals).findByRole("article", { name: "Walk daily" });
    expect(within(goals).queryByText("Finish the Raft paper")).toBeNull();
    await user.click(within(goal).getByRole("button", { name: "Pause goal" }));
    expect(await within(goal).findByRole("button", { name: "Resume goal" })).toBeTruthy();
    expect(fake.requests("POST", "/goals/")).toHaveLength(1);
    expect(fake.learning.goals[0].state).toBe("paused");
  });

  it("turns a nudge type on or off in one action", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, seed);
    const nudges = await screen.findByRole("region", { name: "Routine nudges" });
    const eye = await within(nudges).findByRole("checkbox", { name: /Eye break/ });
    expect((eye as HTMLInputElement).checked).toBe(false);
    await user.click(eye);
    await waitFor(() => expect((eye as HTMLInputElement).checked).toBe(true));
    expect(fake.requests("PATCH", "/routine-items/")).toHaveLength(1);
  });

  it("pauses a practice in one action", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, seed);
    const practice = await screen.findByRole("article", { name: "Walk 20 minutes" });
    await user.click(within(practice).getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(fake.learning.practices[0].state).toBe("paused"));
  });

  it("keeps a reflection and shows the care response when it is needed", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, seed);
    const reflections = await screen.findByRole("region", { name: "Reflections" });
    await user.type(within(reflections).getByLabelText("What's on your mind?"), "Everything feels hopeless lately.");
    await user.click(within(reflections).getByRole("button", { name: "Keep this" }));
    expect(await within(reflections).findByText(/Everything feels hopeless lately/)).toBeTruthy();
    expect(within(reflections).getByRole("note").textContent).toMatch(/someone you trust/i);
  });

  it("opens this week's check-in and accepts a proposed change", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, seed);
    const checkin = await screen.findByRole("region", { name: "Weekly check-in" });
    await user.click(within(checkin).getByRole("button", { name: "Open this week's check-in" }));
    const proposal = await within(checkin).findByRole("article", { name: /Walk daily/ });
    await user.click(within(proposal).getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(fake.learning.checkin!.proposals[0].state).toBe("accepted"));
  });
});
