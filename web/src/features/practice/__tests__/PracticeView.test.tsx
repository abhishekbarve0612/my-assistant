// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { sampleAction, type FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Distributed systems");
  fake.learning.availability = 30;
  fake.actions.push(
    sampleAction({ id: "c1", workspace_id: workspace.id, kind: "commitment", state: "accepted", title: "Sketch a split-vote timeline" }),
    sampleAction({ id: "p1", workspace_id: workspace.id, kind: "todo", personal: true, state: "accepted", title: "Walk 20 minutes", goal_id: null }),
  );
  return `/workspaces/${workspace.id}/practice`;
}

const practice = async () => (await screen.findByRole("region", { name: "Practice" })) as HTMLElement;

async function submit(answer: string) {
  const user = userEvent.setup();
  const view = await practice();
  await user.type(await within(view).findByLabelText("Question or task"), "Why are election timeouts randomised?");
  await user.type(within(view).getByLabelText("Your answer"), answer);
  await user.click(within(view).getByRole("button", { name: "Save attempt" }));
  return { user, view };
}

describe("Practice", () => {
  it("keeps personal items out of a workspace's learning views", async () => {
    renderApp("/", {}, seed);
    const view = await practice();
    expect(await within(view).findByRole("article", { name: /split-vote timeline/ })).toBeTruthy();
    expect(within(view).queryByText("Walk 20 minutes")).toBeNull();
  });

  it("labels an attempt by what was observed, never as tested or mastered", async () => {
    renderApp("/", {}, seed);
    const { view } = await submit("```{enter}def timeout(): return random(150, 300){enter}```");
    const attempt = await within(view).findByRole("article", { name: /Why are election timeouts randomised/ });
    expect(within(attempt).getByText(/Work submitted · not run/)).toBeTruthy();
    expect(view.textContent).not.toMatch(/tested|mastered|mastery/i);
  });

  it("retries an interrupted attempt upload with the same request, and saves it once", async () => {
    const { fake } = renderApp("/", {}, (fake) => { const path = seed(fake); fake.failNext("POST /workspaces/w1/attempts", { network: true }); return path; });
    const { view } = await submit("Two candidates rarely time out together.");
    await within(view).findByRole("article", { name: /Why are election timeouts randomised/ });
    const posts = fake.requests("POST", "/workspaces/w1/attempts");
    expect(posts).toHaveLength(2);
    expect(posts[0].body?.request_id).toBe(posts[1].body?.request_id);
    expect(fake.learning.attempts).toHaveLength(1);
  });

  it("keeps the answer when saving fails", async () => {
    renderApp("/", {}, (fake) => { const path = seed(fake); fake.failNext("POST /workspaces/w1/attempts", { status: 500, message: "The server had a problem." }); return path; });
    const { view } = await submit("Two candidates rarely time out together.");
    expect(await within(view).findByText(/server had a problem/)).toBeTruthy();
    expect((within(view).getByLabelText("Your answer") as HTMLTextAreaElement).value).toBe("Two candidates rarely time out together.");
  });

  it("shows feedback with its rubric, takes a dispute, and a usefulness signal", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (fake) => {
      const path = seed(fake);
      fake.learning.addAttempt("w1", { prompt: "What is a term?", answer: "A leader's lifetime.", feedback: { text: "Close: a term can end with no leader.", rubric: "Names what a term is and when it ends." } });
      return path;
    });
    const view = await practice();
    const attempt = await within(view).findByRole("article", { name: /What is a term/ });
    expect(within(attempt).getByText(/Self-reported/)).toBeTruthy();
    expect(within(attempt).getByText(/Names what a term is and when it ends/)).toBeTruthy();
    await user.click(within(attempt).getByRole("button", { name: "Useful" }));
    await waitFor(() => expect(fake.requests("POST", "/feedback")[0]?.body).toMatchObject({ target_kind: "attempt_feedback", useful: true }));
    await user.click(within(attempt).getByRole("button", { name: "Dispute" }));
    await user.type(within(attempt).getByLabelText("Why do you disagree?"), "The paper says a term always starts with an election.");
    await user.click(within(attempt).getByRole("button", { name: "Send dispute" }));
    expect(await within(attempt).findByText("Disputed")).toBeTruthy();
  });

  it("asks a due recall question and records the answer", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (fake) => {
      const path = seed(fake);
      fake.learning.recall.push({ id: "q1", workspace_id: "w1", question: "What breaks a split vote?", answer_hint: "Randomised election timeouts.", origin: {}, interval_days: 1, due_on: "2026-10-22", state: "active" });
      return path;
    });
    const view = await practice();
    const card = await within(view).findByRole("article", { name: /What breaks a split vote/ });
    await user.click(within(card).getByRole("button", { name: "Show the answer" }));
    expect(within(card).getByText("Randomised election timeouts.")).toBeTruthy();
    await user.click(within(card).getByRole("button", { name: "I remembered" }));
    await waitFor(() => expect(fake.requests("POST", "/recall-items/q1/results")[0]?.body).toMatchObject({ passed: true }));
  });
});
