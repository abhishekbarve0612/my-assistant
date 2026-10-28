// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { sampleAction, type FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";
import App from "../../../App";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer, minutes: number | null = 30) {
  const workspace = fake.addWorkspace("Distributed systems");
  fake.learning.availability = minutes;
  fake.actions.push(
    sampleAction({ id: "c1", workspace_id: workspace.id, kind: "commitment", state: "accepted", title: "Sketch a split-vote timeline", minutes: 15, smaller_version: "Describe it in three sentences.", smaller_minutes: 5 }),
    sampleAction({ id: "s1", workspace_id: workspace.id, kind: "suggestion", state: "suggested", title: "Read section 5.4", minutes: 10 }),
  );
  return workspace;
}

const plan = async (title = "Distributed systems") => (await screen.findByRole("list", { name: `Plan for ${title}` })) as HTMLElement;

describe("Today", () => {
  it("never shows a suggestion as accepted work", async () => {
    renderApp("/today", {}, (fake) => { seed(fake); });
    const list = await plan();
    expect(within(list).getByRole("article", { name: /split-vote timeline/ })).toBeTruthy();
    expect(within(list).queryByText(/Read section 5.4/)).toBeNull();
    const suggestion = await screen.findByRole("article", { name: /Read section 5.4/ });
    expect(within(suggestion).getByText("Suggested")).toBeTruthy();
    expect(within(suggestion).getByRole("button", { name: "Accept" })).toBeTruthy();
  });

  it("shows the evening summary until it is closed", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/today", {}, (fake) => {
      const workspace = seed(fake);
      fake.eveningSummary = {
        local_date: "2026-10-22",
        dismissed: false,
        workspaces: [{
          workspace_id: workspace.id,
          workspace_title: workspace.title,
          done: [{ id: "a1", title: "Read chapter 3", minutes: 20 }],
          moved: [],
          next: { id: "a2", title: "Solve two DSA problems", minutes: 30 },
        }],
      };
    });
    const card = await screen.findByRole("region", { name: "This evening" });
    expect(within(card).getByText(/Read chapter 3/)).toBeTruthy();
    expect(within(card).getByText(/Solve two DSA problems \(30 min\)/)).toBeTruthy();
    expect(within(card).queryByText(/Moved/)).toBeNull();
    await user.click(within(card).getByRole("button", { name: "Got it" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "This evening" })).toBeNull());
    expect(fake.eveningSummary.dismissed).toBe(true);
  });

  it("shows a completion on the task at once", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/today", {}, (fake) => { seed(fake); });
    const card = within(await plan()).getByRole("article", { name: /split-vote timeline/ });
    await user.click(within(card).getByRole("button", { name: "Done" }));
    await waitFor(() => expect(within(card).queryByRole("button", { name: "Done" })).toBeNull());
    expect(within(card).getByText("Done")).toBeTruthy();
    expect(fake.actions.find((a) => a.id === "c1")!.state).toBe("completed");
  });

  it("reloads when the app comes back after a while, showing changes made elsewhere", async () => {
    const { fake } = renderApp("/today", {}, (fake) => { seed(fake); });
    within(await plan()).getByRole("button", { name: "Done" });
    fake.actions.find((a) => a.id === "c1")!.state = "completed"; // marked done on the laptop
    const visibility = vi.spyOn(document, "visibilityState", "get");
    const now = vi.spyOn(Date, "now");
    visibility.mockReturnValue("hidden"); now.mockReturnValue(1_000_000);
    document.dispatchEvent(new Event("visibilitychange"));
    visibility.mockReturnValue("visible"); now.mockReturnValue(1_000_000 + 60_000);
    document.dispatchEvent(new Event("visibilitychange"));
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Plan for Distributed systems" })).queryByRole("button", { name: "Done" })).toBeNull());
    visibility.mockRestore(); now.mockRestore();
  });

  it("opens the same plan again after a refresh, without duplicating items", async () => {
    const first = renderApp("/today", {}, (fake) => { seed(fake); });
    expect(within(await plan()).getAllByRole("article")).toHaveLength(1);
    const fake = first.fake;
    cleanup();
    vi.stubGlobal("fetch", fake.fetch);
    window.history.replaceState(null, "", "/today");
    render(<App />);
    expect(within(await plan()).getAllByRole("article")).toHaveLength(1);
    expect(fake.learning.plans.size).toBe(1);
    expect(fake.learning.plans.values().next().value!.revisions).toBe(1);
  });

  it("sends a question from Today straight into Talk", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/today", {}, (fake) => { seed(fake); });
    await user.type(await screen.findByLabelText("Ask anything"), "What should I do tonight?{Enter}");
    await waitFor(() => expect(window.location.pathname).toBe("/chat"));
    expect(fake.personalThread?.role).toBe("mentor");
    expect(await screen.findByText("What should I do tonight?")).toBeTruthy();
  });

  it("sends a workspace question into that workspace's newest ordinary thread", async () => {
    const user = userEvent.setup();
    let threadId = "";
    renderApp("/today", {}, (fake) => { const w = seed(fake); threadId = fake.addThread(w.id, "Raft", "tutor").id; });
    await user.selectOptions(await screen.findByLabelText("Where to ask"), "Distributed systems");
    await user.type(screen.getByLabelText("Ask anything"), "What is a term?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(window.location.pathname).toMatch(new RegExp(`/threads/${threadId}$`)));
  });

  it("asks for today's minutes and plans only what fits a 10-minute day", async () => {
    const user = userEvent.setup();
    renderApp("/today", {}, (fake) => {
      const workspace = seed(fake, null);
      fake.actions.push(sampleAction({ id: "c2", workspace_id: workspace.id, kind: "commitment", state: "accepted", title: "Explain one term change", minutes: 10 }));
    });
    const minutes = await screen.findByLabelText("Minutes today");
    expect((minutes as HTMLInputElement).value).toBe("30"); // a real value, so one click plans the day
    await user.clear(minutes);
    await user.type(minutes, "10");
    await user.click(screen.getByRole("button", { name: "Plan my day" }));
    const list = await plan();
    expect(within(list).getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual(["Explain one term change"]);
    expect(screen.getByText(/10 minutes today/)).toBeTruthy();
  });

  it("offers shrink, defer, or drop for each catch-up item, in neutral words", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/today", {}, (fake) => {
      const workspace = seed(fake);
      fake.learning.catchUp = { id: "cu1", created_at: "2026-10-22T04:00:00Z", items: [
        { reminder_id: "r1", target_kind: "action", target_id: "c1", workspace_id: workspace.id, title: "Sketch a split-vote timeline", due_at: "2026-10-21T12:30:00Z", options: ["shrink", "defer", "drop"] },
        { reminder_id: "r2", target_kind: "weekly_checkin", target_id: "wk1", workspace_id: null, title: "Weekly check-in", due_at: "2026-10-20T13:30:00Z", options: ["open", "dismiss"] },
      ] };
    });
    const card = await screen.findByRole("region", { name: "While you were away" });
    const item = within(card).getByRole("listitem", { name: /split-vote timeline/ });
    for (const name of ["Do the smaller version", "Not today", "Drop"]) expect(within(item).getByRole("button", { name })).toBeTruthy();
    expect(within(within(card).getByRole("listitem", { name: /Weekly check-in/ })).getByRole("button", { name: "Dismiss" })).toBeTruthy();
    expect(card.textContent).not.toMatch(/overdue|failed|behind|streak/i);
    await user.click(within(item).getByRole("button", { name: "Drop" }));
    await waitFor(() => expect(fake.actions.find((a) => a.id === "c1")!.state).toBe("dropped"));
  });

  it("shows the accepted-plan revision when a task changes to its smaller version", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/today", {}, (fake) => { seed(fake); });
    const card = within(await plan()).getByRole("article", { name: /split-vote timeline/ });
    await user.click(within(card).getByRole("button", { name: "Do the smaller version" }));
    const status = await screen.findByText(/Plan updated/);
    expect(status.textContent).toContain("Describe it in three sentences.");
    const saves = fake.requests("POST", "/workspaces/w1/daily-plans").filter((r) => r.body?.expected_revision);
    expect(saves).toHaveLength(1);
    expect(within(await plan()).getByRole("article", { name: /three sentences/ })).toBeTruthy();
  });

  it("resumes from the workspace bookmark", async () => {
    renderApp("/today", {}, (fake) => {
      const workspace = seed(fake);
      fake.learning.bookmarks.set(workspace.id, { resolved: ["Why terms only go up"], difficulty: "Split votes", next_step: "Sketch two candidates timing out together", refs: [], revision: "b1", origin: "assistant", created_at: "2026-10-21T18:00:00Z", workspace_id: workspace.id });
    });
    const resume = await screen.findByRole("region", { name: "Pick up where you left off" });
    expect(await within(resume).findByText("Sketch two candidates timing out together")).toBeTruthy();
    expect(within(resume).getByRole("link", { name: /Continue/ }).getAttribute("href")).toBe("/workspaces/w1");
  });

  it("keeps personal items in Today, apart from learning work", async () => {
    renderApp("/today", {}, (fake) => {
      const workspace = seed(fake);
      fake.actions.push(sampleAction({ id: "p1", workspace_id: workspace.id, kind: "todo", personal: true, state: "accepted", title: "Walk 20 minutes", goal_id: null, minutes: 20 }));
    });
    const personal = await screen.findByRole("region", { name: "For you" });
    expect(await within(personal).findByText("Walk 20 minutes")).toBeTruthy();
    expect(within(await plan()).queryByText("Walk 20 minutes")).toBeNull();
  });
});

it("keeps the plan available and names a failed due-recall read", async () => {
  renderApp("/today", {}, (fake) => { seed(fake); fake.failNext("GET /recall-items/due", { status: 503 }); });
  await plan();
  await screen.findByText("Couldn't load due recall. Your plan is still available.");
  await userEvent.click(screen.getByRole("button", { name: "Retry due recall" }));
  await waitFor(() => expect(screen.queryByText("Couldn't load due recall. Your plan is still available.")).toBeNull());
});
