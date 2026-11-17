// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { navigate } from "../../../router";
import { renderApp, seedThread } from "../../../testing";
import { FakeServer } from "../../../api/fake";
import { FocusPanel } from "../FocusPanel";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("keeps a changed aim in the editor when saving fails", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.failNext(`PUT /threads/${thread.id}/intention`, { status: 422, message: "Aim not accepted." });
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  const aim = await screen.findByLabelText("What do you want from this session?") as HTMLInputElement;
  await user.type(aim, "Understand quorum sizes");
  await user.click(screen.getByRole("button", { name: "Set aim" }));
  await screen.findByText("Aim not accepted.");
  expect(aim.value).toBe("Understand quorum sizes");
  await user.click(screen.getByRole("button", { name: "Set aim" }));
  await screen.findByText("Understand quorum sizes", { selector: "p" });
  expect(fake.requests("PUT", "/threads/")).toHaveLength(2);
});

it("keeps a parked question when its save fails", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.failNext(`POST /threads/${thread.id}/tangents`, { status: 422, message: "Question not accepted." });
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  const panel = await screen.findByRole("region", { name: "Session focus" });
  await user.click(within(panel).getByText("Parked"));
  const question = within(panel).getByLabelText("Park a side question") as HTMLInputElement;
  await user.type(question, "How does the outbox work?");
  await user.click(within(panel).getByRole("button", { name: "Park" }));
  await screen.findByText("Question not accepted.");
  expect(question.value).toBe("How does the outbox work?");
});

it("recovers both session drafts after navigation without applying them", async () => {
  const user = userEvent.setup();
  let conversation = "";
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    conversation = `/workspaces/${workspace.id}/threads/${thread.id}`;
    return conversation;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  await user.type(await screen.findByLabelText("What do you want from this session?"), "Compare the isolation levels");
  const panel = screen.getByRole("region", { name: "Session focus" });
  await user.click(within(panel).getByText("Parked"));
  await user.type(within(panel).getByLabelText("Park a side question"), "Research predicate locks");
  await user.click(screen.getByRole("button", { name: "Close Conversation settings" }));
  await user.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  act(() => navigate(conversation));
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  expect((await screen.findByLabelText("What do you want from this session?") as HTMLInputElement).value).toBe("Compare the isolation levels");
  const returned = screen.getByRole("region", { name: "Session focus" });
  await user.click(within(returned).getByText("Parked"));
  expect((within(returned).getByLabelText("Park a side question") as HTMLInputElement).value).toBe("Research predicate locks");
  expect(fake.requests("PUT", "/threads/")).toHaveLength(0);
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});

it("offers a session-control retry after a read failure while chat remains usable", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.failNext(`GET /threads/${thread.id}/intention`, { status: 503, message: "Focus unavailable." });
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  const retry = await screen.findByRole("button", { name: "Retry session controls" });
  await user.type(screen.getByLabelText("Message"), "The chat still works");
  expect((screen.getByRole("button", { name: "Send" }) as HTMLButtonElement).disabled).toBe(false);
  await user.click(retry);
  await screen.findByLabelText("What do you want from this session?");
  expect(screen.queryByRole("button", { name: "Retry session controls" })).toBeNull();
});

it("refuses a second park submit until the first one finishes", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  await screen.findByLabelText("What do you want from this session?");
  const panel = screen.getByRole("region", { name: "Session focus" });
  await user.click(within(panel).getByText("Parked"));
  const question = within(panel).getByLabelText("Park a side question") as HTMLInputElement;
  await user.type(question, "A single side question");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let calls = 0;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith("/tangents") && init?.method === "POST") { calls++; await gate; }
    return fake.fetch(input, init);
  });
  try {
    act(() => {
      fireEvent.submit(question.closest("form")!);
      fireEvent.submit(question.closest("form")!);
    });
    expect(calls).toBe(1);
    expect(question.matches(":disabled")).toBe(true);
  } finally { release(); }
  await waitFor(() => expect(question.value).toBe(""));
  expect(fake.focus.tangents.filter((tangent) => tangent.state === "parked")).toHaveLength(1);
});

it("reuses a parked question's request identity after an uncertain save and navigation", async () => {
  const user = userEvent.setup();
  let conversation = "";
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.failNext(`POST /threads/${thread.id}/tangents`, { network: true });
    fake.failNext(`POST /threads/${thread.id}/tangents`, { network: true });
    conversation = `/workspaces/${workspace.id}/threads/${thread.id}`;
    return conversation;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  await screen.findByLabelText("What do you want from this session?");
  await user.click(screen.getByText("Parked", { selector: "summary" }));
  await user.type(screen.getByLabelText("Park a side question"), "Retry this one question");
  await user.click(screen.getByRole("button", { name: "Park" }));
  await screen.findByText("Can't reach the assistant server.");
  const firstId = fake.requests("POST", "/threads/")[0].body?.request_id;
  await user.click(screen.getByRole("button", { name: "Close Conversation settings" }));
  await user.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  act(() => navigate(conversation));
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  await screen.findByLabelText("What do you want from this session?");
  await user.click(screen.getByText("Parked", { selector: "summary" }));
  await user.click(screen.getByRole("button", { name: "Park" }));
  await screen.findByText("Retry this one question", { selector: ".parked-item > span" });
  const posts = fake.requests("POST", "/threads/");
  expect(posts).toHaveLength(3);
  expect(posts.map((post) => post.body?.request_id)).toEqual([firstId, firstId, firstId]);
});

it("keeps a confirmed save distinct from a failed follow-up refresh", async () => {
  const user = userEvent.setup();
  let intentionPath = "";
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    intentionPath = `/threads/${thread.id}/intention`;
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "Conversation settings" }));
  await user.type(await screen.findByLabelText("What do you want from this session?"), "A saved aim");
  fake.failNext(`GET ${intentionPath}`, { status: 503 });
  await user.click(screen.getByRole("button", { name: "Set aim" }));
  await screen.findByRole("button", { name: "Retry session controls" });
  await screen.findByText("Aim saved. It applies from the next reply.");
  expect((screen.getByLabelText("What do you want from this session?") as HTMLInputElement).value).toBe("");
  await user.click(screen.getByRole("button", { name: "Retry session controls" }));
  await screen.findByText("A saved aim", { selector: ".intention-row p" });
  expect(fake.requests("PUT", "/threads/")).toHaveLength(1);
});

it("ignores an older session snapshot after a newer refresh", async () => {
  const fake = new FakeServer();
  const { workspace, thread } = seedThread(fake);
  const first = { thread_id: thread.id, workspace_id: workspace.id, text: "An older aim", status: "open" as const, status_text: "not marked yet", created_at: fake.now(), closed_at: null };
  fake.focus.intentions.set(thread.id, first);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const startedRead = new Promise<void>((resolve) => { started = resolve; });
  let held = false;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(input, init);
    if (!held && String(input).endsWith(`/threads/${thread.id}/intention`)) {
      held = true; started(); await gate;
    }
    return response;
  });
  const view = render(<FocusPanel workspaceId={workspace.id} threadId={thread.id} refreshKey={0} />);
  try {
    await startedRead;
    fake.focus.intentions.set(thread.id, { ...first, text: "The current aim" });
    view.rerender(<FocusPanel workspaceId={workspace.id} threadId={thread.id} refreshKey={1} />);
    await screen.findByText("The current aim", { selector: ".intention-row p" });
  } finally { await act(async () => { release(); await gate; }); }
  expect(screen.queryByText("An older aim", { selector: ".intention-row p" })).toBeNull();
  expect(screen.getByText("The current aim", { selector: ".intention-row p" })).toBeTruthy();
});
