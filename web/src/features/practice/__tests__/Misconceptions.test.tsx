// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Java");
  fake.adaptive.addMisconception(workspace.id, "Expects a HashMap to keep insertion order", {
    state: "proposed", origin: "model",
    evidence: [
      { kind: "feedback", id: "f1", attempt_id: "a1", quote: "in the order you put the keys in", label: "What order does a HashMap iterate in?", at: fake.now() },
      { kind: "interview_score", id: "s1", attempt_id: "a2", quote: "keep insertion order like a list", label: "Interview: correctness 2/4", at: fake.now() },
    ],
  });
  return `/workspaces/${workspace.id}/practice`;
}

const panel = async () => (await screen.findByRole("region", { name: "Mistakes that keep coming back" })) as HTMLElement;

describe("Mistakes that keep coming back", () => {
  it("shows a proposal with its quotes, and practises it once he confirms", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const path = seed(f);
      f.adaptive.nextExercise = {
        prompt: "You print users from a map in sign-up order. Which map do you use?",
        hint: "What does each map promise about iteration?",
        expected: "LinkedHashMap: it keeps insertion order.",
        rubric: ["Names LinkedHashMap", "Says HashMap has no order"],
      };
      f.adaptive.nextGrade = { result: "correct", summary: "Right map, clear reason.", marks: [{ kind: "good", quote: "LinkedHashMap", message: "The right choice." }] };
      return path;
    });
    const view = await panel();
    const card = await within(view).findByRole("article", { name: "Expects a HashMap to keep insertion order" });
    expect(within(card).getByText("Suggested from 2 of your answers")).toBeTruthy();
    expect(within(card).getByText("in the order you put the keys in")).toBeTruthy();

    await user.click(within(card).getByRole("button", { name: "Yes, that's me" }));
    const open = await within(view).findByText(/Clean days: 0 of 2/);
    const live = open.closest("article") as HTMLElement;
    await user.click(within(live).getByRole("button", { name: "Practise this" }));

    const exercise = await within(view).findByRole("article", { name: /Apply it: Expects a HashMap/ });
    expect(within(exercise).getByText(/sign-up order/)).toBeTruthy();
    expect(within(exercise).queryByText(/A correct answer/)).toBeNull();
    await user.type(within(exercise).getByLabelText("Your answer"), "A LinkedHashMap, since HashMap has no order.");
    await user.click(within(exercise).getByRole("button", { name: "Check my answer" }));

    expect(await within(view).findByText("Correct")).toBeTruthy();
    expect(within(view).getByText(/LinkedHashMap: it keeps insertion order/)).toBeTruthy();
    await waitFor(() => expect(within(view).getByText(/Clean days: 1 of 2/)).toBeTruthy());
    expect(fake.requests("POST", "/exercises/")[0]?.body).toMatchObject({ hints_used: 0 });
  });

  it("says plainly when no model wrote an exercise", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const path = seed(f);
      f.adaptive.misconceptions[0].state = "open";
      return path;
    });
    const view = await panel();
    const live = await within(view).findByRole("article", { name: "Expects a HashMap to keep insertion order" });
    await user.click(within(live).getByRole("button", { name: "Practise this" }));
    expect(await within(view).findByText(/No live model is set up, so no exercise was written/)).toBeTruthy();
    expect(within(view).queryByLabelText("Your answer")).toBeNull();
    await user.click(within(view).getByRole("button", { name: "Try again" }));
    expect(fake.requests("POST", "/exercises/")).toHaveLength(1);
    expect(await within(view).findByText(/No live model is set up/)).toBeTruthy();
  });

  it("marks a teach-back himself when nothing checks it", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, (f) => {
      const path = seed(f);
      f.adaptive.misconceptions[0].state = "open";
      return path;
    });
    const view = await panel();
    const live = await within(view).findByRole("article", { name: "Expects a HashMap to keep insertion order" });
    await user.click(within(live).getByRole("button", { name: "Teach it back" }));
    const exercise = await within(view).findByRole("article", { name: /Teach it back/ });
    expect(within(exercise).queryByRole("button", { name: "Show a hint" })).toBeNull();
    await user.type(within(exercise).getByLabelText("Your answer"), "HashMap promises no order; LinkedHashMap keeps insertion order.");
    await user.click(within(exercise).getByRole("button", { name: "Check my answer" }));
    const group = await within(view).findByRole("group", { name: "Mark it yourself" });
    expect(within(view).getByText(/No live model checked this/)).toBeTruthy();
    await user.click(within(group).getByRole("button", { name: "I got it right" }));
    expect(await within(view).findByText(/marked by you/)).toBeTruthy();
    await waitFor(() => expect(within(view).getByText(/Clean days: 1 of 2/)).toBeTruthy());
  });
});

describe("Adaptive recall", () => {
  it("says why a question is due, takes partly with low confidence, and can retire it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const workspace = f.addWorkspace("Java");
      f.learning.recall.push({
        id: "r1", workspace_id: workspace.id, question: "What does LinkedHashMap keep?", answer_hint: "Insertion order.", origin: {},
        interval_days: 7, due_on: "2026-10-20", state: "active", why: "Last answered right 7 days ago; waiting since 2026-10-20.",
      }, {
        id: "r2", workspace_id: workspace.id, question: "Is HashMap ordered?", answer_hint: "No.", origin: {},
        interval_days: 3, due_on: "2026-10-22", state: "active", why: "New: first review since you kept it.",
      });
      return `/workspaces/${workspace.id}/practice`;
    });
    const view = (await screen.findByRole("region", { name: "Practice" })) as HTMLElement;
    const card = await within(view).findByRole("article", { name: "What does LinkedHashMap keep?" });
    expect(within(card).getByText("Last answered right 7 days ago; waiting since 2026-10-20.")).toBeTruthy();
    await user.click(within(card).getByRole("button", { name: "Show the answer" }));
    await user.click(within(card).getByLabelText("I wasn't sure of it"));
    await user.click(within(card).getByRole("button", { name: "Partly" }));
    expect(await within(card).findByText("It comes back in 7 days.")).toBeTruthy();
    expect(fake.requests("POST", "/recall-items/r1/results")[0]?.body).toMatchObject({ result: "partly", confidence: "low" });

    const other = within(view).getByRole("article", { name: "Is HashMap ordered?" });
    await user.click(within(other).getByText("More"));
    await user.click(within(other).getByRole("button", { name: "Retire it" }));
    expect(await within(other).findByText("Retired. It won't come back.")).toBeTruthy();
    expect(fake.learning.recall.find((r) => r.id === "r2")?.state).toBe("dismissed");
  });
});

describe("Repairing an earlier answer", () => {
  function withAttempt(fake: FakeServer) {
    const workspace = fake.addWorkspace("Java");
    fake.learning.addAttempt(workspace.id, { prompt: "Which map keeps insertion order?", answer: "HashMap keeps it.", feedback: { text: "HashMap has no order.", rubric: "Names the right map" } });
    return `/workspaces/${workspace.id}/practice`;
  }

  it("saves his improved answer as a new attempt and leaves the original", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, withAttempt);
    const original = await screen.findByRole("article", { name: "Which map keeps insertion order?" });
    await user.click(within(original).getByRole("button", { name: "Improve this answer" }));
    const box = within(original).getByLabelText("Your improved answer");
    await user.clear(box);
    await user.type(box, "LinkedHashMap keeps insertion order.");
    await user.click(within(original).getByRole("button", { name: "Save improved answer" }));
    expect(await screen.findByText("Your improved answer. The earlier one is kept as it was.")).toBeTruthy();
    const [revision, first] = fake.learning.attempts;
    expect(revision.revises_id).toBe(first.id);
    expect(first.answer).toBe("HashMap keeps it.");
  });

  it("asks him to try first, and says so when no model can write a version", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, withAttempt);
    const original = await screen.findByRole("article", { name: "Which map keeps insertion order?" });
    await user.click(within(original).getByRole("button", { name: "Show me a better version" }));
    expect(within(original).getByText(/try improving it yourself first/)).toBeTruthy();
    await user.click(within(original).getByRole("button", { name: "Show it anyway" }));
    expect(await within(original).findByText(/No model is connected/)).toBeTruthy();
  });

  it("shows the better version with notes that quote his answer", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, (f) => {
      f.focus.nextRewrite = { text: "LinkedHashMap keeps insertion order; HashMap promises none.", notes: [{ quote: "HashMap keeps it", change: "HashMap makes no order promise." }] };
      return withAttempt(f);
    });
    const original = await screen.findByRole("article", { name: "Which map keeps insertion order?" });
    await user.click(within(original).getByRole("button", { name: "Show me a better version" }));
    await user.click(within(original).getByRole("button", { name: "Show it anyway" }));
    const better = await within(original).findByLabelText("A better version");
    expect(within(better).getByText("HashMap keeps it")).toBeTruthy();
  });
});
