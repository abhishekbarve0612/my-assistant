// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer, sampleAction } from "../../../api/fake";
import { DebriefToday, ownerEvening } from "../DebriefToday";
import { DebriefSettings } from "../DebriefSettings";
import { DebriefHistory } from "../DebriefHistory";
import { CommissionCard } from "../../today/CommissionCard";
import { TodayView } from "../../today/TodayView";

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); localStorage.clear(); });
function setup() {
  const fake = new FakeServer(); const workspace = fake.addWorkspace("Algorithms");
  const record = fake.debrief.add({ went_well: [{ id: "s0", ref: { kind: "dsa_recap", id: "session-1:reasoning" }, text: "You explained the running count.", quote: "Each entry is visited once." }], noticed: [{ key: "edge", kind: "repeat", text: "Edge cases came up twice.", refs: [{ kind: "exercise", id: "x1" }] }] });
  fake.debrief.evidence.push({ ref: record.went_well[0].ref, at: fake.now(), day: record.covers_date, workspace_id: workspace.id, source: "dsa", topic: "Arrays", topic_key: "arrays", polarity: "strength", categories: [], item: "p:problem-1", label: "Running count", quote: "Each entry is visited once.", note: "A supported reason." });
  vi.stubGlobal("fetch", fake.fetch); return { fake, record, workspace };
}

it("opens exact evidence and does not confuse a DSA recap dimension with a session id", async () => {
  const { fake } = setup();
  // The canonical thread is looked up through the real session-shaped endpoint.
  const p = fake.dsa.addProblem();
  const w = fake.workspaces[0]; const t = fake.addThread(w.id, "DSA", "dsa_tutor");
  fake.dsa.sessions.push({ id: "session-1", workspace_id: w.id, thread_id: t.id, problem: p, mode: "tutor", style: null, language: "java", guidance: "ask_first", pen_paper: true, state: "ended", step: 1, steps: [], events: [], cases: [], flags: [], brief_state: "no_model", brief: null, recap_state: "no_model", recap: null, interview_session_id: null, created_at: fake.now(), ended_at: fake.now() });
  render(<DebriefToday />);
  await userEvent.click(await screen.findByRole("button", { name: "You explained the running count." }));
  const drawer = await screen.findByRole("dialog", { name: "Debrief evidence" });
  expect(await within(drawer).findByText("Each entry is visited once.")).toBeTruthy();
  const link = await within(drawer).findByRole("link", { name: "Open DSA recap" });
  expect(link.getAttribute("href")).toBe(`/workspaces/${w.id}/threads/${t.id}`);
});

it("explains correction consequences and reads back a lost response without replaying feedback", async () => {
  const { fake, record } = setup();
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/feedback")) throw new TypeError("lost response");
    return response;
  });
  render(<DebriefToday />);
  await userEvent.click(await screen.findByRole("button", { name: "You explained the running count." }));
  await screen.findByText(/stop counting in future debriefs/);
  await userEvent.click(screen.getByRole("button", { name: "That's not right" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "You explained the running count." })).toBeNull());
  expect(fake.requests("POST", `/debriefs/${record.id}/feedback`)).toHaveLength(1);
});

it("doesn't duplicate tasks that are already in the day plan", async () => {
  const { record } = setup();
  record.tasks = [{ key: "task", finding_key: "edge", kind: "practise", main: true, title: "Already in the plan", reason: "Edge cases", minutes: 10, finish_condition: "Explain it", smaller_version: "One example", smaller_minutes: 3, refs: [], workspace_id: "w", goal_id: "g", state: "planned", action_id: "a", action_state: "suggested" }];
  render(<DebriefToday />);
  await screen.findByRole("heading", { name: "Yesterday, looked over" });
  expect(screen.queryByRole("heading", { name: "Already in the plan" })).toBeNull();
  expect(screen.getByText(/in your day plan/)).toBeTruthy();
});

it("keeps Today quiet with no debrief or absent backend routes", async () => {
  const fake = new FakeServer(); fake.failNext("GET /debriefs/today", { missing: true }); vi.stubGlobal("fetch", fake.fetch);
  const view = render(<DebriefToday />);
  await waitFor(() => expect(fake.requests("GET", "/debriefs/today")).toHaveLength(1));
  expect(view.container.textContent).toBe("");
});

it("opens a dated history record without creating another debrief", async () => {
  const { fake } = setup(); render(<DebriefHistory />);
  await userEvent.click(await screen.findByRole("button", { name: /You explained the running count/ }));
  await screen.findByRole("dialog", { name: /Daily debrief/ });
  expect(fake.requests("POST", "/debriefs/run")).toHaveLength(0);
});

it("checks saved settings after a lost save and preserves the editable choice", async () => {
  const { fake } = setup();
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/debriefs/settings") && init?.method === "PUT") throw new TypeError("lost response");
    return response;
  });
  render(<DebriefSettings />);
  await userEvent.selectOptions(await screen.findByLabelText("Debrief tone"), "gentle");
  await userEvent.click(screen.getByRole("button", { name: "Save debrief settings" }));
  await screen.findByRole("button", { name: "Check saved debrief settings" });
  await userEvent.click(screen.getByRole("button", { name: "Check saved debrief settings" }));
  await screen.findByText(/Saved choices checked/);
  expect((screen.getByLabelText("Debrief tone") as HTMLSelectElement).value).toBe("gentle");
  expect(fake.requests("PUT", "/debriefs/settings")).toHaveLength(1);
});

it("uses the owner's timezone for the 17:00 control", () => {
  expect(ownerEvening("Asia/Kolkata", new Date("2026-10-24T11:29:00Z"))).toBe(false);
  expect(ownerEvening("Asia/Kolkata", new Date("2026-10-24T11:30:00Z"))).toBe(true);
  expect(ownerEvening("America/Los_Angeles", new Date("2026-10-24T11:30:00Z"))).toBe(false);
});

it("bounds writing polls and never triggers a write while checking", async () => {
  const { fake, record } = setup(); record.state = "writing";
  vi.useFakeTimers();
  await act(async () => { render(<DebriefToday />); });
  await act(async () => { await vi.advanceTimersByTimeAsync(35_000); });
  expect(screen.getByRole("button", { name: "Check debrief status" })).toBeTruthy();
  expect(fake.requests("GET", `/debriefs/${record.id}`)).toHaveLength(12);
  expect(fake.requests("POST", "/debriefs/run")).toHaveLength(0);
});

it("requires checking after lost tone feedback, including after remount", async () => {
  const { fake } = setup();
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/feedback")) throw new TypeError("lost response");
    return response;
  });
  const view = render(<DebriefToday />);
  await userEvent.click(await screen.findByRole("button", { name: "Too soft" }));
  await screen.findByRole("button", { name: "Check saved debrief" }); view.unmount();
  render(<DebriefToday />);
  const button = await screen.findByRole("button", { name: "Too soft" });
  expect(button.matches(":disabled")).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Check saved debrief" }));
  await screen.findByText(/Debrief tone: blunt/);
  expect(fake.debrief.settings.tone).toBe("blunt");
});

it("retains an uncertain owner run across navigation and never automatically runs again", async () => {
  const { fake } = setup();
  vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-10-24T12:00:00Z"));
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/debriefs/run")) throw new TypeError("lost response");
    return response;
  });
  const view = render(<DebriefToday />);
  await userEvent.click(await screen.findByRole("button", { name: "Look over today so far" }));
  await screen.findByRole("button", { name: "Check latest debrief" }); view.unmount();
  render(<DebriefToday />);
  await screen.findByRole("button", { name: "Check latest debrief" });
  expect(fake.requests("POST", "/debriefs/run")).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Check latest debrief" }));
  await screen.findByText("Looking over today…");
  expect(fake.requests("POST", "/debriefs/run")).toHaveLength(1);
});

it("sets a card-only task aside without implying its work was completed", async () => {
  const { record } = setup();
  record.tasks = [{ key: "task", finding_key: "edge", kind: "practise", main: true, title: "Dry run one case", reason: "An edge case was missed", minutes: 10, finish_condition: "Trace empty input", smaller_version: "Name an edge case", smaller_minutes: 2, refs: [], workspace_id: null, goal_id: null, state: "card_only", action_id: null }];
  render(<DebriefToday />);
  await userEvent.click(await screen.findByRole("button", { name: "Not now" }));
  await screen.findByText("Set aside");
  expect(record.tasks[0].state).toBe("not_now");
  expect(screen.queryByRole("button", { name: "Not now" })).toBeNull();
});

it("lets an uncertain correction close its evidence sheet to reach recovery", async () => {
  const { fake, record } = setup();
  fake.failNext(`POST /debriefs/${record.id}/feedback`, { network: true });
  render(<DebriefToday />);
  await userEvent.click(await screen.findByRole("button", { name: "You explained the running count." }));
  await userEvent.click(screen.getByRole("button", { name: "That's not right" }));
  await screen.findByRole("button", { name: "Check saved debrief" });
  const close = screen.getByRole("button", { name: "Close Debrief evidence" });
  expect(close.matches(":disabled")).toBe(false);
  await userEvent.click(close);
  expect(screen.queryByRole("dialog", { name: "Debrief evidence" })).toBeNull();
});

it("offers acceptance and smaller versions for a suggested task already in the plan", async () => {
  const { fake, workspace } = setup();
  const action = sampleAction({ workspace_id: workspace.id, title: "Try one dry run", state: "suggested", smaller_version: "Trace one element", smaller_minutes: 2 });
  fake.actions.push(action);
  render(<CommissionCard action={action} onChange={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Accept" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Accept smaller version" })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Accept" }));
  await waitFor(() => expect(fake.actions.find((a) => a.id === action.id)?.state).toBe("accepted"));
});

it("makes new focus suggestions actionable as soon as a writing debrief becomes ready", async () => {
  const { fake, workspace, record } = setup(); record.state = "writing";
  const action = sampleAction({ id: "new-focus", workspace_id: workspace.id, title: "Just-written focus", state: "suggested", kind: "suggestion", planned_on: fake.learning.today, smaller_version: "Trace one element", smaller_minutes: 2 });
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith(`/debriefs/${record.id}`)) {
      record.state = "ready"; fake.actions.push(action);
      const key = `${workspace.id}:${fake.learning.today}`; const stored = fake.learning.plans.get(key)!;
      stored.plan = { ...stored.plan, action_ids: [action.id], items: [{ slot: "primary", action_id: action.id, recall_ids: [], minutes: action.minutes, optional: false }] };
    }
    return fake.fetch(url, init);
  });
  render(<TodayView data={{ workspaces: [workspace], workspacesError: null, reloadWorkspaces: async () => {}, addWorkspace: () => {}, providerMode: "demo" }} />);
  const accept = await screen.findByRole("button", { name: "Accept" }, { timeout: 3500 });
  expect(screen.getAllByRole("heading", { name: "Just-written focus" })).toHaveLength(1);
  expect(accept).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Accept smaller version" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Done" })).toBeTruthy());
  expect(screen.getByRole("heading", { name: "Trace one element" })).toBeTruthy();
});

it("reports acceptance accurately if saving the smaller version fails", async () => {
  const { fake, workspace } = setup();
  const action = sampleAction({ workspace_id: workspace.id, state: "suggested", smaller_version: "One example", smaller_minutes: 2 });
  fake.actions.push(action); fake.failNext(`POST /actions/${action.id}/shrink`, { status: 422, code: "invalid", message: "Cannot shrink now" });
  const changed = vi.fn(); const replanned = vi.fn();
  render(<CommissionCard action={action} onChange={changed} onShrunk={replanned} />);
  await userEvent.click(screen.getByRole("button", { name: "Accept smaller version" }));
  await screen.findByText(/accepted at its original size/);
  expect(fake.actions[0].state).toBe("accepted");
  expect(changed).toHaveBeenCalledWith(expect.objectContaining({ state: "accepted" }));
  expect(replanned).not.toHaveBeenCalled();
});
