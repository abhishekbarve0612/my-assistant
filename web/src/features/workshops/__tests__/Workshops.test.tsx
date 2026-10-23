// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const CODE = "class RateLimiter { private int tokens; boolean tryAcquire() { return tokens-- > 0; } }";

function planned(fake: FakeServer) {
  fake.workshops.nextPlan = [
    { title: "Token bucket", task: "Write a class that hands out tokens.", checks: ["Keeps a count of tokens", "Refuses when empty"],
      hints: ["What must be remembered?", "An int field works.", "Decrement and compare with zero."], reference: "int tokens; tryAcquire checks tokens > 0." },
    { title: "Refill", task: "Refill tokens over time.", checks: ["Refills on a schedule"], hints: ["a", "b", "c"], reference: "Use a scheduled refill." },
  ];
  return `/workspaces/${fake.addWorkspace("Spring").id}/workshops`;
}

async function start(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByText("Start a workshop"));
  await user.type(screen.getByLabelText("What do you want to build?"), "A rate limiter");
  await user.click(screen.getByRole("button", { name: "Plan it with me" }));
  return (await screen.findByRole("region", { name: "Step 1: Token bucket" })) as HTMLElement;
}

describe("Workshops", () => {
  it("shows hints one at a time and keeps the reference back until he asks", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, planned);
    const step = await start(user);
    const setup = screen.getByText("Start a workshop");
    expect(setup.closest("details")?.open).toBe(false);
    expect(document.activeElement).toBe(setup);
    expect(within(step).queryByText(/What must be remembered/)).toBeNull();
    await user.click(within(step).getByRole("button", { name: "Show a nudge" }));
    expect(await within(step).findByText("What must be remembered?")).toBeTruthy();
    expect(within(step).getByText("Hints used: 1 of 3. They show in the review.")).toBeTruthy();
    expect(within(step).getByRole("button", { name: "Show a pointer" })).toBeTruthy();

    expect(within(step).queryByLabelText("Reference")).toBeNull();
    await user.click(within(step).getByRole("button", { name: "See the reference" }));
    await user.click(within(step).getByRole("button", { name: "Show it" }));
    expect(await within(step).findByLabelText("Reference")).toBeTruthy();
  });

  it("reviews a submission with quotes and opens the next step when every check is met", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const path = planned(f);
      f.workshops.nextReview = { summary: "Both checks are there.", results: [
        { result: "met", quote: "private int tokens;", message: "Counted." },
        { result: "met", quote: "tokens-- > 0", message: "Refuses at zero." },
      ] };
      return path;
    });
    const step = await start(user);
    await user.click(within(step).getByLabelText("Your work for this step"));
    await user.paste(CODE);
    await user.click(within(step).getByRole("button", { name: "Submit for review" }));
    expect(await screen.findByRole("region", { name: "Step 2: Refill" })).toBeTruthy();
    expect(fake.requests("POST", "/workshop-steps/")[0]?.body).toMatchObject({ kind: "paste", content: CODE });
    await user.click(screen.getByText("Token bucket"));
    expect(screen.getByText("private int tokens;")).toBeTruthy();
    expect(screen.getAllByText("Work submitted · not run").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Reference")).toBeTruthy(); // shown once the step is done
  });

  it("lets him tick the checks himself when no model reviews it", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, planned);
    const step = await start(user);
    await user.click(within(step).getByLabelText("Your work for this step"));
    await user.paste(CODE);
    await user.click(within(step).getByRole("button", { name: "Submit for review" }));
    expect(await within(step).findByText(/No model is connected to review it/)).toBeTruthy();
    await user.click(within(step).getByRole("checkbox", { name: "Keeps a count of tokens" }));
    await user.click(within(step).getByRole("checkbox", { name: "Refuses when empty" }));
    await user.click(within(step).getByRole("button", { name: "Save my check" }));
    expect(await screen.findByRole("region", { name: "Step 2: Refill" })).toBeTruthy();
  });

  it("says plainly when no model planned it, and he can write his own steps", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => `/workspaces/${f.addWorkspace("Spring").id}/workshops`);
    await user.click(await screen.findByText("Start a workshop"));
    await user.type(screen.getByLabelText("What do you want to build?"), "Outbox");
    await user.click(screen.getByRole("button", { name: "Plan it with me" }));
    expect(await screen.findByText(/No model is connected, so nothing was planned/)).toBeTruthy();

    await user.click(screen.getByText("Start a workshop"));
    await user.type(screen.getByLabelText("What do you want to build?"), "Outbox by hand");
    await user.click(screen.getByLabelText("I'll write the steps myself"));
    await user.type(screen.getByLabelText("Step title"), "Table");
    await user.type(screen.getByLabelText("What to build"), "Add the outbox table.");
    await user.type(screen.getByLabelText("Checks"), "Has an outbox table{enter}Has a status column");
    await user.click(screen.getByRole("button", { name: "Start it" }));
    expect(await screen.findByRole("region", { name: "Step 1: Table" })).toBeTruthy();
    await waitFor(() => expect(fake.workshops.workshops[0].steps[0].checks).toEqual(["Has an outbox table", "Has a status column"]));
  });
});
