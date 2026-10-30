// @vitest-environment jsdom
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { checkHabit, type Habit } from "../../api/personalCoaching";
import { HabitCard, HabitForm } from "./HabitExperiments";

const habit: Habit = { id: "habit", revision: 2, state: "active", goal_id: "goal", title: "Read a page", cue: "After tea", action: "Read one page", obstacle: "Tired", smaller_action: "Read one sentence", review_on: null, support_mode: "listen", support_state: "available", support_message: "A small step is enough.", checkins: [] };
const goal = { id: "goal", workspace_id: "me", title: "Read", state: "active" as const, revision: "1", personal: true, created_at: "", updated_at: "" };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads the canonical experiment after the real check-in response", async () => {
  const urls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init) => { urls.push(`${init.method} ${url}`); return Response.json(init.method === "POST" ? { id: "checkin", experiment_id: "habit", outcome: "done", self_report: true } : { ...habit, revision: 3, checkins: [{ id: "checkin", outcome: "done", note: null, self_report: true }] }); }));
  const result = await checkHabit(habit, "done", "", "one-check");
  expect(result.id).toBe("habit"); expect(result.checkins).toHaveLength(1);
  expect(urls[1]).toBe("GET /api/v1/me/habits/habit");
});

it("preserves a recovered edit and requires explicit review of a changed base", async () => {
  const user = userEvent.setup(); const props = { goals: [goal], workspace: "me", onAdded: vi.fn(), onGoal: vi.fn(), onCancel: vi.fn(), onReload: async () => true };
  const view = render(<HabitForm {...props} base={habit} />);
  const field = screen.getByLabelText("The small action"); await user.clear(field); await user.type(field, "My revised action"); view.unmount();
  render(<HabitForm {...props} base={{ ...habit, revision: 4 }} />);
  expect((screen.getByLabelText("The small action") as HTMLInputElement).value).toBe("My revised action");
  await user.click(screen.getByRole("button", { name: "Use current experiment as base" }));
  expect((screen.getByRole("button", { name: "Save experiment proposal" }) as HTMLButtonElement).disabled).toBe(false);
});

it("keeps the original report command after a lost response and failed reload", async () => {
  const user = userEvent.setup(); const requests: Record<string, unknown>[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url, init) => { requests.push(JSON.parse(init.body)); throw Error("offline"); }));
  const view = render(<StrictMode><HabitCard habit={habit} onChange={vi.fn()} onEdit={vi.fn()} onReload={async () => false} /></StrictMode>);
  await user.click(screen.getByRole("button", { name: "I did it" }));
  await user.click(await screen.findByRole("button", { name: "Reload experiments" }));
  view.unmount();
  render(<HabitCard habit={habit} onChange={vi.fn()} onEdit={vi.fn()} onReload={async () => false} />);
  await user.click(screen.getByRole("button", { name: "Retry saved experiment change" }));
  await waitFor(() => expect(requests).toHaveLength(4));
  expect(new Set(requests.map(r => r.request_id)).size).toBe(1);
});
