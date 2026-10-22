// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Prepared for you", () => {
  it("shows quiet cards that don't count toward the badge, and dismisses them", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const workspace = f.addWorkspace("Java");
      f.focus.addPrepared(workspace.id, { kind: "reference", action_title: "Read about TreeMap", result: { title: "Maps", heading: "Ordering", excerpt: "A TreeMap keeps keys sorted." } });
      f.focus.addPrepared(workspace.id, { kind: "exercise", target_label: "Expects HashMap to keep order", result: { exercise_id: "ex1" } });
      return "/inbox";
    });
    const section = await screen.findByRole("region", { name: "Prepared for you" });
    expect(within(section).getByText("A TreeMap keeps keys sorted.")).toBeTruthy();
    expect(within(section).getByRole("link", { name: "Open practice" })).toBeTruthy();
    expect(screen.getByText("Nothing waiting")).toBeTruthy(); // quiet: not in the inbox count
    const card = within(section).getByRole("article", { name: "Reference: Maps" });
    await user.click(within(card).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(fake.focus.prepared[0].state).toBe("dismissed"));
    expect(within(section).queryByText("A TreeMap keeps keys sorted.")).toBeNull();
  });

  it("shows a short brief on returning to a workspace after a break", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, (f) => {
      const workspace = f.addWorkspace("Java");
      f.focus.returnBriefs.set(workspace.id, {
        workspace_id: workspace.id, away_days: 3, last_active_at: "2026-10-19T10:00:00Z", next_step: "Try a TreeMap example",
        intentions: [], parked: [{ id: "tg1", text: "Kafka exactly-once" }], parked_count: 1, recall_due: 2,
        upcoming: [{ id: "a1", title: "Read about TreeMap", due_at: null }], prepared: [],
      });
      return `/workspaces/${workspace.id}`;
    });
    const brief = await screen.findByRole("region", { name: "Welcome back" });
    expect(within(brief).getByText(/It's been 3 days/)).toBeTruthy();
    expect(within(brief).getByText("Where you left off: Try a TreeMap example")).toBeTruthy();
    expect(within(brief).getByText("Parked: Kafka exactly-once")).toBeTruthy();
    expect(within(brief).getByRole("link", { name: "2 recall questions due" })).toBeTruthy();
    await user.click(within(brief).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: "Welcome back" })).toBeNull();
  });
});
