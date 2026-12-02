// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("adds a long practice list to the discussion without using the chat composer", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  await user.click(await screen.findByText("Add practice list", { selector: "summary" }));
  const list = Array.from({ length: 40 }, (_, index) =>
    `Exercise ${index + 1} with a deliberately descriptive title that supplies enough text to verify a long practice list paste`,
  ).join("\n");
  expect(list.length).toBeGreaterThan(4000);
  fireEvent.change(screen.getByLabelText("Problem list"), { target: { value: list } });
  await user.click(screen.getByRole("button", { name: "Save practice list" }));
  await user.click(await screen.findByText("Pasted practice list · 40 problems"));
  await user.click(screen.getByRole("button", { name: "Pick a problem" }));
  expect(screen.getByText(/^Try Exercise \d+ with a deliberately descriptive title/)).toBeTruthy();
  expect(fake.studyCoach.data.discussion).toHaveLength(0);
});

it("keeps an unsent message in the composer when the chat model is unavailable", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  const composer = await screen.findByLabelText<HTMLTextAreaElement>("Message your Study Coach");
  const message = "I want to practice reasoning on my own for a week.";
  await user.type(composer, message);
  await user.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Study Coach chat needs a live model.");
  expect(composer.value).toBe(message);
  expect(fake.studyCoach.data.discussion).toHaveLength(0);
});

it("keeps a draft available for editing after the discussion moves on", async () => {
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.data.discussion.push(
    {
      role: "assistant", text: "Here’s your draft.", created_at: "2026-10-22T04:00:00Z",
      actions: [{ kind: "add_subscription", id: "draft", draft: {
        name: "Algorithms", provider: "Example Academy", subject: "Graph practice",
      } }],
    },
    { role: "user", text: "What else should I practice?", created_at: "2026-10-22T04:02:00Z" },
    { role: "assistant", text: "Look at where your reasoning stalls.", created_at: "2026-10-22T04:02:01Z" },
  );
  await screen.findByText("Look at where your reasoning stalls.");
  expect(screen.getByRole("button", { name: "Edit details" })).toBeTruthy();
});

it("opens a clean discussion and keeps saved tracks and subscriptions", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.replyToDiscussion = text => ({
    reply: "Which subscription would you like to start with?",
    actions: [{ kind: "add_subscription", id: text.includes("new") ? "second-draft" : "first-draft" }],
  });
  fake.studyCoach.route("POST", "/study-coach/tracks", { title: "DSA", goal: "Practice search" });
  fake.studyCoach.route("POST", "/study-coach/subscriptions", {
    name: "Saved course", provider: "Saved Academy", subject: "Math",
  });
  fake.studyCoach.data.discussion.push({
    role: "assistant", text: "Your old draft is waiting.", track_id: fake.studyCoach.data.tracks[0].id,
    created_at: "2026-10-22T04:00:00Z",
    actions: [{ kind: "add_subscription", id: "old", draft: { provider: "Old Academy" } }],
  });
  await screen.findByText("Your old draft is waiting.");
  await user.type(screen.getByLabelText("Message your Study Coach"), "Unsent old text");
  await user.click(screen.getByRole("button", { name: "New discussion" }));
  await screen.findByText("New discussion started.");
  expect(screen.queryByText("Your old draft is waiting.")).toBeNull();
  expect(screen.getByLabelText<HTMLTextAreaElement>("Message your Study Coach").value).toBe("");
  expect(screen.getByLabelText<HTMLSelectElement>("Discuss a track").value).toBe("");
  expect(fake.studyCoach.data.tracks).toHaveLength(1);
  expect(fake.studyCoach.data.subscriptions).toHaveLength(1);

  await user.click(screen.getByRole("button", { name: "Set up a subscription" }));
  await screen.findByText("Which subscription would you like to start with?");
  expect(fake.studyCoach.data.discussion[0]).toMatchObject({ track_id: null });
  const draft = () => fake.studyCoach.data.discussion.at(-1)?.actions?.find(action => action.kind === "add_subscription");
  const firstDraft = draft()?.id;
  await user.click(screen.getByRole("button", { name: "New subscription" }));
  await waitFor(() => expect(fake.studyCoach.data.discussion).toHaveLength(4));
  expect(draft()?.id).toBeTruthy();
  expect(draft()?.id).not.toBe(firstDraft);
});

it("creates and unlocks the private vault, then saves a subscription and study track", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");

  await user.click(await screen.findByRole("button", { name: "Create encrypted vault" }));
  expect(await screen.findByText("fake-study-recovery-key-000000000000")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Confirm recovery key" }));
  await screen.findByRole("heading", { name: "Today’s study" });

  await user.click(screen.getByRole("button", { name: "Add subscription" }));
  await user.type(screen.getByLabelText("Subscription name"), "HelloInterview");
  await user.type(screen.getByLabelText("Provider"), "HelloInterview");
  await user.type(screen.getByLabelText("Subject or use"), "System design");
  await user.click(screen.getByRole("button", { name: "Save subscription" }));
  await waitFor(() => expect(fake.studyCoach.data.subscriptions).toHaveLength(1));

  await user.click(screen.getByRole("button", { name: "Add track" }));
  await user.type(screen.getByLabelText("Track name"), "System design prep");
  await user.type(screen.getByLabelText("What are you aiming for?"), "Prepare for a system design interview.");
  await user.type(screen.getByLabelText("Deadline (optional)"), "2026-12-01");
  await user.selectOptions(screen.getByLabelText("Pace"), "sustainable");
  await user.click(screen.getByLabelText("HelloInterview"));
  await user.click(screen.getByRole("button", { name: "Create track" }));
  await waitFor(() => expect(fake.studyCoach.data.tracks).toHaveLength(1));
  expect(fake.studyCoach.data.tracks[0].subscription_ids).toEqual(["sub-1"]);
  expect(fake.studyCoach.data.tracks[0].pace).toBe("sustainable");
  expect(screen.queryByRole("button", { name: "Accept milestone" })).toBeNull();
  expect(await screen.findByRole("heading", { name: "System design prep", level: 3 })).toBeTruthy();
});

it("renders coach Markdown and keeps starting and sending a note separate", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.email = { configured: true, state: "connected", address: "owner@example.com" };
  fake.studyCoach.data.discussion.push({
    role: "assistant",
    text: "**Two options**: 1) Short examples. 2) More variety. Which feels better?",
    created_at: "2026-10-22T04:00:00Z",
    direction_draft: {
      id: "draft", title: "DSA practice", goal: "Build confidence with one pattern",
      pace: "sustainable", target_date: null, weekly_minutes: 90,
    },
  });
  expect((await screen.findByText("Two options")).tagName).toBe("STRONG");
  expect(screen.getByText("Short examples.").closest("li")).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Email me a fresh note" }).disabled).toBe(false);
  await user.click(screen.getByRole("button", { name: "Start coaching" }));
  expect(await screen.findByText("Study coaching started.")).toBeTruthy();
  expect(fake.studyCoach.data.deliveries).toHaveLength(0);
  await user.click(await screen.findByRole("button", { name: "Email me a fresh note" }));
  expect(await screen.findByText("A fresh study note was sent.")).toBeTruthy();
  expect(fake.studyCoach.data.deliveries[0].kind).toBe("on_demand");
});

it("shows a held draft with what the check found, then sends it anyway", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.email = { configured: true, state: "connected", address: "owner@example.com" };
  fake.studyCoach.rejectNextNote = {
    subject: "More practice", body: "Solve four or five array problems today.",
    failed: ["Doesn't name the exact work"],
  };

  await user.click(await screen.findByRole("button", { name: "Email me a fresh note" }));

  expect(await screen.findByText(/nothing was sent/)).toBeTruthy();
  const found = screen.getByRole("list", { name: "What the check found" });
  expect(within(found).getByText("Doesn't name the exact work")).toBeTruthy();
  const draft = screen.getByRole("article", { name: "Held draft" });
  expect(within(draft).getByText("Solve four or five array problems today.")).toBeTruthy();
  expect(fake.studyCoach.data.deliveries).toHaveLength(0);
  expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();

  await user.click(screen.getByRole("button", { name: "Send anyway" }));

  expect(await screen.findByText("A fresh study note was sent.")).toBeTruthy();
  expect(screen.queryByRole("article", { name: "Held draft" })).toBeNull();
  expect(fake.studyCoach.data.deliveries[0].body).toBe("Solve four or five array problems today.");
  await user.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText("Written by demo")).toBeTruthy();
  expect(screen.getByText("Sent despite: Doesn't name the exact work")).toBeTruthy();
});

it("keeps the fresh email action visible before Gmail is connected", async () => {
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  expect((await screen.findByRole<HTMLButtonElement>("button", { name: "Email me a fresh note" })).disabled).toBe(true);
  expect(screen.getByText("Connect Gmail to send a note.")).toBeTruthy();
});

it("selects the new track after Start coaching and continues its setup discussion", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.data.discussion_id = "new-discussion";
  fake.studyCoach.data.discussion.push(
    {
      role: "user", track_id: null, text: "I want to work through DSA without hints first.",
      created_at: "2026-10-22T04:00:00Z",
    },
    {
      role: "assistant", track_id: null, text: "Here’s the direction for your experiment.",
      created_at: "2026-10-22T04:01:00Z",
      direction_draft: {
        id: "draft", title: "Independent DSA practice", goal: "Reason independently",
        pace: "balanced", target_date: null, weekly_minutes: null,
      },
    },
  );
  fake.studyCoach.replyToDiscussion = () => ({ reply: "Let’s pick up where you left off." });

  await user.click(await screen.findByRole("button", { name: "Start coaching" }));
  await screen.findByText("Study coaching started.");
  const [track] = fake.studyCoach.data.tracks;
  expect(track.status).toBe("active");
  const picker = await screen.findByLabelText<HTMLSelectElement>("Discuss a track");
  expect(picker.value).toBe(track.id);
  expect(screen.getByText("I want to work through DSA without hints first.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Start coaching" })).toBeNull();
  await user.type(screen.getByLabelText("Message your Study Coach"), "How do I begin?");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Let’s pick up where you left off.");
  expect(fake.studyCoach.data.discussion.at(-1)?.track_id).toBe(track.id);
});

it("sends a note and saves a reviewed subscription from the coach reply", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.email = { configured: true, state: "connected", address: "owner@example.com" };
  fake.studyCoach.route("POST", "/study-coach/tracks", { title: "DSA", goal: "Prepare for interviews" });
  const track = fake.studyCoach.data.tracks[0];
  fake.studyCoach.data.discussion.push({
    role: "assistant", text: "I can email the plan and add your subscription.",
    track_id: track.id, created_at: "2026-10-22T04:00:00Z",
    actions: [
      { kind: "send_note" },
      { kind: "add_subscription", draft: { name: "Algorithms", provider: "Example Academy", subject: "DSA" } },
    ],
  });

  const reply = within((await screen.findByText("I can email the plan and add your subscription.")).closest("article")!);
  expect(fake.studyCoach.data.deliveries).toHaveLength(0);
  expect(fake.studyCoach.data.subscriptions).toHaveLength(0);
  await user.click(reply.getByRole("button", { name: "Send a fresh study email" }));
  expect(await screen.findByText("A fresh study note was sent.")).toBeTruthy();
  await user.click(reply.getByRole("button", { name: "Add this subscription" }));
  expect(await reply.findByText("Subscription saved.")).toBeTruthy();
  expect(fake.studyCoach.data.subscriptions[0].name).toBe("Algorithms");
  expect(fake.studyCoach.data.deliveries).toHaveLength(1);
});

it("links directly to practice problems already chosen for today's plan", async () => {
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.route("POST", "/study-coach/tracks", { title: "DSA", goal: "Practice search" });
  const track = fake.studyCoach.data.tracks[0];
  fake.studyCoach.route("POST", `/study-coach/tracks/${track.id}/milestones`, {
    title: "Practice finding the boundary", finish_condition: "Explain your loop invariant", minutes: 30,
  });
  const url = "https://leetcode.com/problems/search-insert-position/";
  fake.studyCoach.data.milestones[0].problems = [{ title: "Search Insert Position", url, difficulty: "Easy", minutes: 30 }];
  expect((await screen.findByRole("link", { name: "Search Insert Position" })).getAttribute("href")).toBe(url);
});

it("prefills known subscription details when reviewing a partial chat draft", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.data.discussion.push({
    role: "assistant", text: "Which provider is Algorithms from?", created_at: "2026-10-22T04:00:00Z",
    actions: [{ kind: "add_subscription", id: "draft", draft: {
      name: "Algorithms", subject: "DSA", url: "https://example.org/algorithms",
    } }],
  });
  const reply = within((await screen.findByText("Which provider is Algorithms from?")).closest("article")!);
  expect(reply.queryByRole("button", { name: "Add this subscription" })).toBeNull();
  await user.click(reply.getByRole("button", { name: "Review details" }));
  expect((reply.getByLabelText("Subscription name") as HTMLInputElement).value).toBe("Algorithms");
  expect((reply.getByLabelText("Subject or use") as HTMLInputElement).value).toBe("DSA");
  expect((reply.getByLabelText("Course URL") as HTMLInputElement).value).toBe("https://example.org/algorithms");
  await user.type(reply.getByLabelText("Provider"), "Example Academy");
  await user.click(reply.getByRole("button", { name: "Save subscription" }));
  expect(await reply.findByText("Subscription saved.")).toBeTruthy();
  expect(fake.studyCoach.data.subscriptions[0].subject).toBe("DSA");
});

it("offers to recover the discussion for a legacy subscription action without fields", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/study-coach");
  fake.studyCoach.vault = { initialized: true, unlocked: true, recovery_confirmed: true };
  fake.studyCoach.replyToDiscussion = () => ({
    reply: "I recovered the details for your review.", actions: [{ kind: "add_subscription", id: "recovered" }],
  });
  fake.studyCoach.data.discussion.push({
    role: "assistant", text: "I can help set up the subscription.", created_at: "2026-10-22T04:00:00Z",
    actions: [{ kind: "add_subscription" }],
  });
  const recover = await screen.findByRole("button", { name: "Use details from this chat" });
  expect(screen.queryByLabelText("Subscription name")).toBeNull();
  await user.click(recover);
  expect(await screen.findByText("I recovered the details for your review.")).toBeTruthy();
  expect(screen.getByText("Add this subscription", { selector: "p" })).toBeTruthy();
  expect(fake.studyCoach.data.subscriptions).toHaveLength(0);
});
