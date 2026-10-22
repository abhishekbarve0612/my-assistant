// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("first run", () => {
  it("opens onboarding before anything else", async () => {
    renderApp("/today", { onboarded: false });
    expect(await screen.findByRole("heading", { name: /get to know you/i })).toBeTruthy();
    expect(screen.queryByRole("navigation", { name: "Primary" })).toBeNull();
  });

  it("does not open onboarding once it is done", async () => {
    renderApp("/today");
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /get to know you/i })).toBeNull();
  });

  it("opens the app when About me isn't installed yet", async () => {
    renderApp("/today", { onboarded: false }, (fake) => fake.failNext("GET /profile", { missing: true }));
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
  });

  it("saves the answers to About me and finishes onboarding", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", { onboarded: false });
    await screen.findByRole("heading", { name: /get to know you/i });

    await user.type(screen.getByLabelText("Work starts"), "09:30");
    await user.type(screen.getByLabelText("Work ends"), "18:30");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.type(screen.getByLabelText("Wake"), "07:00");
    await user.type(screen.getByLabelText("Lunch"), "13:00");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.clear(screen.getByLabelText("Weekdays"));
    await user.type(screen.getByLabelText("Weekdays"), "45");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.type(screen.getByLabelText("Goals, one per line"), "Finish the Raft paper{enter}Walk daily");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByRole("radio", { name: /gentle/i }));
    await user.click(screen.getByRole("button", { name: "Finish" }));

    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
    expect(fake.profile.onboarded_at).not.toBeNull();
    expect(fake.profile.work_hours.mon).toEqual({ start: "09:30", end: "18:30" });
    expect(fake.profile.work_hours.sat).toBeUndefined();
    expect(fake.profile.routine).toMatchObject({ wake: "07:00", lunch: "13:00" });
    expect(fake.profile.weekly_availability.tue).toBe(45);
    expect(fake.profile.goals).toEqual(["Finish the Raft paper", "Walk daily"]);
    expect(fake.profile.directness).toBe("gentle");
    expect(fake.requests("PUT", "/profile").at(-1)?.body?.expected_revision).toBe("initial");
  });

  it("can be skipped and still records that the first run happened", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", { onboarded: false });
    await user.click(await screen.findByRole("button", { name: "Skip for now" }));
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
    expect(fake.profile.onboarded_at).not.toBeNull();
  });
});
