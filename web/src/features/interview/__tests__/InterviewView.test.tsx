// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../../../App";
import type { FakeServer } from "../../../api/fake";
import type { InterviewReview, Readiness } from "../../../api/contracts";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Interview prep");
  fake.interview.addQuestion("Reverse a singly linked list", "dsa", { topic: "Linked lists" });
  fake.interview.addQuestion("Find the middle node of a linked list", "dsa", { topic: "Linked lists" });
  return workspace;
}

const timer = async () => (await screen.findByRole("timer", { name: "Time left" })).textContent;

async function startDsa(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Start interview" }));
  await screen.findByRole("region", { name: "DSA interview" });
}

const SCORED: Omit<InterviewReview, "id" | "question_id" | "question_text"> = {
  state: "ready", summary: "A clear iterative approach.", gap: "Name the space cost.",
  help: { hints: 0, clarifications: 0, help: 0 }, problem: null, attempt_id: "at1", feedback_id: "fb1", recall_item_id: null,
  updated_at: "2026-10-22T05:00:00Z",
  scores: [
    { id: "sc1", dimension: "approach", score: 3, quote: "walk the list with prev and cur", quote_from: "answer", note: "Sound plan.", disputed: false },
    { id: "sc2", dimension: "edge_cases", score: 1, quote: "singly linked list", quote_from: "question", note: "Empty list not covered.", disputed: false },
  ],
};

describe("Interview", () => {
  it("keeps practice feedback mounted and reads final reviews when the session ends", async () => {
    const user = userEvent.setup();
    renderApp("/interview", {}, fake => { seed(fake); fake.interview.nextFeedback = [SCORED]; });
    await user.selectOptions(await screen.findByLabelText("Mode"), "practice");
    await startDsa(user);
    const feedbackHeading = await screen.findByRole("heading", { name: "Feedback" });
    await user.click(screen.getByRole("button", { name: "End interview" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "End interview" }));
    await screen.findByText("This interview has ended.");
    expect(screen.getByRole("heading", { name: "Feedback" })).toBe(feedbackHeading);
    await screen.findByText("A clear iterative approach.");
  });

  it("shows how spoken answers sounded, with what to work on", async () => {
    const user = userEvent.setup();
    renderApp("/interview", {}, fake => {
      seed(fake);
      fake.interview.nextFeedback = [SCORED];
      fake.interview.nextDelivery = {
        questions: [{ question_id: "q", number: 1, seconds: 95, words: 300, pace: 190, fillers: { basically: 6 }, filler_rate: 2, longest_seconds: 95, notes: ["Fast: about 190 words a minute. Slow down at the key point."] }],
        seconds: 95, pace: 190, filler_rate: 2, fillers: { basically: 6 }, focus: ["pace"], caveat: "Counted from the transcript, which leaves out many ums and uhs.",
      };
    });
    await startDsa(user);
    await user.click(screen.getByRole("button", { name: "End interview" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "End interview" }));
    const card = await screen.findByRole("article", { name: "How it sounded" });
    expect(card.textContent).toContain('About 190 words a minute over 1 min 35 s of speaking; filler words: "basically" ×6.');
    expect(card.textContent).toContain("To work on: pace.");
    expect(card.textContent).toContain("Question 1: Fast");
  });

  it("focuses manual question entry, confirms a save, and retains writing across Close", async () => {
    const user = userEvent.setup();
    renderApp("/interview/questions", {}, fake => { seed(fake); });
    await user.click(await screen.findByRole("button", { name: "Add a question yourself" }));
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Question" }));
    await user.type(screen.getByRole("textbox", { name: "Question" }), "Explain a stable partition.");
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Add a question yourself" }));
    await user.click(screen.getByRole("button", { name: "Add a question yourself" }));
    expect((screen.getByRole("textbox", { name: "Question" }) as HTMLTextAreaElement).value).toBe("Explain a stable partition.");
    await user.click(screen.getByRole("button", { name: "Add question" }));
    await screen.findByText("Question added to approved questions.");
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Question" }));
  });

  it("keeps the phone clock and answer draft available while interview tools collapse", async () => {
    const user = userEvent.setup();
    renderApp("/interview", {}, fake => { seed(fake); });
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
    await startDsa(user);
    const summary = await screen.findByText("Interview and editor tools");
    const tools = summary.closest("details")!;
    expect(tools.open).toBe(false);
    expect(await screen.findByRole("timer", { name: "Time left" })).toBeTruthy();
    expect(screen.getByRole("article", { name: "Current question" })).toBeTruthy();
    const composer = await screen.findByRole("textbox", { name: "Message" });
    await user.type(composer, "My unsent approach uses two pointers.");
    await user.click(summary);
    expect(screen.getByRole("button", { name: "Ask for a hint" })).toBeTruthy();
    await user.click(summary);
    expect(screen.getByRole("textbox", { name: "Message" })).toBe(composer);
    expect((composer as HTMLTextAreaElement).value).toBe("My unsent approach uses two pointers.");
  });

  it("keeps setup choices when retrying a failed interview history request", async () => {
    const user = userEvent.setup();
    renderApp("/interview", {}, (fake) => {
      seed(fake);
      fake.failNext("GET /interview/sessions", { status: 503, code: "unavailable", message: "History is temporarily unavailable." });
    });
    await screen.findByRole("button", { name: "Start interview" });
    await user.selectOptions(screen.getByLabelText("Mode"), "practice");
    await user.clear(screen.getByLabelText("Minutes"));
    await user.type(screen.getByLabelText("Minutes"), "25");
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByText(/Your interviews couldn't be loaded/)).toBeNull());
    expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("practice");
    expect((screen.getByLabelText("Minutes") as HTMLInputElement).value).toBe("25");
  });

  it("shows one unavailable state and recovers after retrying an updated server", async () => {
    const user = userEvent.setup();
    renderApp("/interview", {}, (fake) => {
      seed(fake);
      fake.failNext("GET /interview/sessions", { status: 404, code: "route_missing", message: "That isn't part of this version of the assistant." });
    });
    expect(await screen.findByRole("heading", { name: "Interview practice is unavailable" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start interview" })).toBeNull();
    expect(screen.queryByText("That isn't part of this version of the assistant.")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: "Start interview" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Interview practice is unavailable" })).toBeNull();
  });

  it("imports questions, reports what came in, and approves them in bulk", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/interview/questions", {}, (fake) => {
      const workspace = seed(fake);
      fake.sources.push({ id: "src1", workspace_id: workspace.id, kind: "markdown", name: "dsa-questions.md", folder_id: null, origin: {}, revision: "r1", updated_at: fake.now() });
      fake.interview.nextImport = {
        new: 2, versions: 0, duplicates: 1, sources: 1, model_problems: [], unreadable: [], no_questions_found: [],
        texts: [{ text: "Detect a cycle in a linked list", outcome: "new" }, { text: "Merge two sorted arrays", outcome: "new" }, { text: "Reverse a singly linked list", outcome: "duplicate" }],
      };
    });
    await user.click(await screen.findByLabelText("dsa-questions.md"));
    await user.click(screen.getByRole("button", { name: "Import 1 file" }));
    const report = await screen.findByRole("status", { name: "Import report" });
    expect(report.textContent).toMatch(/2 new.*1 already in your bank/);

    expect(await screen.findByRole("article", { name: "Detect a cycle in a linked list" })).toBeTruthy();
    await user.click(screen.getByLabelText("Select all"));
    await user.click(screen.getByRole("button", { name: "Approve 2" }));
    await waitFor(() => expect(fake.interview.questions.filter((q) => q.state === "approved")).toHaveLength(4));
    expect(screen.getByRole("button", { name: /Approved \(4\)/ })).toBeTruthy();
  });

  it("runs on the server's clock: hints are counted, pausing stops time, and a reload keeps it right", async () => {
    const user = userEvent.setup();
    let fake!: FakeServer;
    ({ fake } = renderApp("/interview", {}, (f) => { seed(f); }));
    await startDsa(user);
    expect(await timer()).toBe("45:00");
    expect(screen.getByText(/Hints are counted in your feedback\. Used on this question: 0/)).toBeTruthy();
    expect(screen.getByRole("article", { name: "Current question" }).textContent).toContain("Reverse a singly linked list");
    expect(screen.getByText("Question 1 of 2")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Ask for a hint" }));
    expect(await screen.findByText(/Used on this question: 1/)).toBeTruthy();

    // Ten minutes pass on the server; a reload shows the time that is really left.
    fake.interview.advance(600);
    const path = window.location.pathname;
    cleanup();
    window.history.replaceState(null, "", path);
    render(<App />);
    expect(await timer()).toBe("35:00");

    await user.click(screen.getByRole("button", { name: "Pause" }));
    expect((await screen.findByRole("timer")).textContent).toContain("Paused");
    fake.interview.advance(3600);
    await user.click(screen.getByRole("button", { name: "Resume" }));
    await waitFor(async () => expect(await timer()).toBe("35:00"));

    await user.click(screen.getByRole("button", { name: "Next question" }));
    expect(await screen.findByText("Question 2 of 2")).toBeTruthy();
    expect(screen.getByText(/Used on this question: 0/)).toBeTruthy();
  });

  it("answers only as the interviewer while it runs, and refuses messages once it has ended", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/interview", {}, (f) => { seed(f); });
    await startDsa(user);
    const box = await screen.findByPlaceholderText("Answer the interviewer…");
    expect(screen.queryByRole("group", { name: "Reply as" })).toBeNull();
    await user.type(box, "Two pointers, prev and cur{enter}");
    await waitFor(() => expect(fake.requests("POST", "/threads/").at(-1)?.body?.role).toBe("interviewer"));

    fake.interview.advance(46 * 60);
    await user.type(box, "One more thought{enter}");
    expect(await screen.findByText(/Time's up: this interview has ended/)).toBeTruthy();
  });

  it("switching to tutoring stops the clock and carries on in the same thread", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/interview", {}, (f) => { seed(f); });
    await startDsa(user);
    const composer = await screen.findByRole("textbox", { name: "Message" });
    await user.type(composer, "Keep my unfinished answer while switching.");
    await user.click(screen.getByRole("button", { name: "Switch to tutoring" }));
    const dialog = await screen.findByRole("dialog", { name: "Switch to tutoring?" });
    await user.click(within(dialog).getByRole("button", { name: "Switch to tutoring" }));
    expect(await screen.findByText(/You switched this interview to tutoring/)).toBeTruthy();
    expect(screen.queryByRole("timer")).toBeNull();
    expect(await screen.findByPlaceholderText("Message your tutor…")).toBe(composer);
    expect((composer as HTMLTextAreaElement).value).toBe("Keep my unfinished answer while switching.");
    expect(fake.threads.find((t) => t.id === fake.interview.sessions[0].thread_id)?.role).toBe("tutor");
  });

  it("shows quoted scores with the help used after it ends, and keeps a dispute", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/interview", {}, (f) => { seed(f); f.interview.nextFeedback = [SCORED]; });
    await startDsa(user);
    await user.click(screen.getByRole("button", { name: "Ask for a hint" }));
    await screen.findByText(/Used on this question: 1/);
    await user.click(screen.getByRole("button", { name: "End interview" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "End interview" }));

    const review = await screen.findByRole("article", { name: "Reverse a singly linked list" });
    expect(within(review).getByText("walk the list with prev and cur")).toBeTruthy();
    expect(within(review).getByText(/Help used: 1 hint\./)).toBeTruthy();
    expect(within(review).getByText(/from the question/)).toBeTruthy();

    await user.click(within(review).getByRole("button", { name: "Dispute the edge cases score" }));
    await user.type(within(review).getByLabelText(/Why is the edge cases score wrong/), "I covered the empty list.");
    await user.click(within(review).getByRole("button", { name: "Save dispute" }));
    expect(await within(review).findByText("Disputed")).toBeTruthy();
    expect(fake.requests("POST", "/interview/scores/sc2/dispute")).toHaveLength(1);
  });

  it("says plainly when nothing was scored instead of inventing feedback", async () => {
    const user = userEvent.setup();
    renderApp("/interview", {}, (f) => {
      seed(f);
      f.interview.nextFeedback = [{ ...SCORED, state: "no_model", summary: null, gap: null, scores: [] }];
    });
    await startDsa(user);
    await user.click(screen.getByRole("button", { name: "End interview" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "End interview" }));
    expect(await screen.findByText(/No live model is set up, so this answer wasn't scored/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask for feedback again" })).toBeTruthy();
  });

  it("labels thin evidence, never predicts a result, and adds a suggestion only when asked", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/interview", {}, (f) => {
      const workspace = seed(f);
      f.interview.readiness = readiness(workspace.id);
    });
    const card = await screen.findByRole("article", { name: "DSA readiness" });
    expect(within(card).getByText(/Not enough evidence yet: 2 of 3/)).toBeTruthy();
    expect(within(card).getByText("Edge cases")).toBeTruthy();
    const page = screen.getByRole("main").textContent ?? "";
    expect(page).not.toMatch(/\b(hire|hired|offer|pass|passed|ready for)\b/i);

    expect(fake.actions).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Add to my to-dos" }));
    expect(await screen.findByText("Added to your to-dos.")).toBeTruthy();
    expect(fake.actions).toHaveLength(1);
    expect(fake.actions[0].created_by).toBe("owner");
  });

  it("shows a read-only readiness card on Today", async () => {
    renderApp("/today", {}, (f) => { const w = seed(f); f.interview.readiness = readiness(w.id); });
    const section = await screen.findByRole("region", { name: "Interview readiness" });
    await userEvent.click(within(section).getByText(/Readiness across/));
    expect(within(section).getByRole("article", { name: "DSA readiness" })).toBeTruthy();
    expect(within(section).queryByRole("button")).toBeNull();
  });
});

function readiness(workspaceId: string): Readiness {
  const summary = {
    sessions: 2, latest_at: "2026-10-22T04:00:00Z",
    confidence: { label: "not_enough_evidence" as const, text: "Not enough evidence yet: 2 of 3 scored sessions." },
    dimensions: [{ dimension: "approach", label: "Approach", median: 3, count: 2 }, { dimension: "edge_cases", label: "Edge cases", median: 1.5, count: 2 }],
  };
  return {
    items: [{ kind: "dsa", title: "DSA", ...summary, topics: [{ topic: "Linked lists", ...summary }] }],
    suggestions: [{
      review_id: "rv1", session_id: "s1", workspace_id: workspaceId, kind: "dsa", retry_question_id: "q1",
      question_text: "Reverse a singly linked list", title: "Work on: empty list and single node edge cases",
      reason: "From your DSA practice on: Reverse a singly linked list", lowest_score: 1, material: [],
    }],
    note: "These are practice scores from your own sessions, with disputed ones left out. They describe how your answers went, not how a real interview would go.",
  };
}
