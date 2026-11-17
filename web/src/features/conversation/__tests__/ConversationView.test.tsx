// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp, seedThread } from "../../../testing";
import { sampleAction, type FakeServer } from "../../../api/fake";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function openThread(seed: (fake: FakeServer, ids: ReturnType<typeof seedThread>) => void = () => {}, replies: "auto" | "manual" = "manual") {
  return renderApp("/", { replies }, (fake) => {
    const ids = seedThread(fake);
    seed(fake, ids);
    return `/workspaces/${ids.workspace.id}/threads/${ids.thread.id}`;
  });
}

const log = () => screen.findByRole("log", { name: "Conversation" });

describe("conversation", () => {
  it("shows only a loader while accepting a send, then exposes Stop for the running reply", async () => {
    const user = userEvent.setup();
    const { fake } = openThread();
    const box = await screen.findByLabelText("Message");
    let release!: () => void;
    const gate = new Promise<void>(resolve => { release = resolve; });
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST" && String(input).endsWith("/turns")) await gate;
      return fake.fetch(input, init);
    });
    await user.type(box, "Explain a term");
    await user.click(screen.getByRole("button", { name: "Send" }));
    const sending = screen.getByRole("button", { name: "Sending message" }) as HTMLButtonElement;
    expect(sending.disabled).toBe(true);
    expect(sending.querySelector("svg")).toBeNull();
    expect(sending.querySelectorAll(".button-spinner")).toHaveLength(1);
    await act(async () => release());
    await screen.findByRole("button", { name: "Stop" });
    expect(fake.requests("POST", "/threads/")).toHaveLength(1);
  });
  it("retries an unconfirmed message without replacing a newer draft", async () => {
    const user = userEvent.setup();
    const { fake } = openThread((fake, { thread }) => {
      fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
      fake.failNext(`POST /threads/${thread.id}/turns`, { network: true });
    });
    const box = await screen.findByLabelText("Message");
    await user.type(box, "Original question");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await screen.findByRole("button", { name: "Retry unconfirmed message" });
    await user.clear(box);
    await user.type(box, "Keep this newer draft");
    await user.click(screen.getByRole("button", { name: "Retry unconfirmed message" }));
    await waitFor(() => expect(fake.requests("POST", "/threads/")).toHaveLength(3));
    expect((box as HTMLTextAreaElement).value).toBe("Keep this newer draft");
    expect(fake.requests("POST", "/threads/")[2].body?.text).toBe("Original question");
  });
  it("streams a reply and saves it", async () => {
    const user = userEvent.setup();
    const { fake } = openThread(undefined, "auto");
    await user.type(await screen.findByLabelText("Message"), "What is a term?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(within(screen.getByRole("log", { name: "Conversation" })).getByText(/Demo reply as your tutor/)).toBeTruthy());
    expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("");
    expect(fake.requests("POST", "/threads/")).toHaveLength(1);
  });

  it("keeps the draft and explains what still works when a send is refused", async () => {
    const user = userEvent.setup();
    openThread((fake, { thread }) => {
      fake.failNext(`POST /threads/${thread.id}/turns`, { status: 429, code: "budget_exceeded", message: "Today's spending limit is used up." });
    });
    const box = await screen.findByLabelText("Message");
    await user.type(box, "Explain log replication");
    await user.click(screen.getByRole("button", { name: "Send" }));
    const notice = await screen.findByRole("alert");
    expect(notice.textContent).toContain("Today's spending limit is used up.");
    expect(notice.textContent).toMatch(/library|notes/i);
    expect((box as HTMLTextAreaElement).value).toBe("Explain log replication");
    expect(within(await log()).queryByText("Explain log replication")).toBeNull();
  });

  it("retries a lost send once with the same request ID and never sends it twice", async () => {
    const user = userEvent.setup();
    const { fake } = openThread((fake, { thread }) => {
      fake.failNext(`POST /threads/${thread.id}/turns`, { status: 0, code: "", message: "", network: true });
      fake.failNext(`POST /threads/${thread.id}/turns`, { status: 0, code: "", message: "", network: true });
    });
    const box = await screen.findByLabelText("Message");
    await user.type(box, "Is this sent?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/couldn't confirm/i);
    expect((box as HTMLTextAreaElement).value).toBe("Is this sent?");
    const posts = fake.requests("POST", "/threads/");
    expect(posts).toHaveLength(2);
    expect(posts[0].body?.request_id).toBe(posts[1].body?.request_id);
  });

  it("changes the reply role without losing the thread's history", async () => {
    const user = userEvent.setup();
    const { fake } = openThread((fake, { thread }) => {
      fake.addMessage(thread.id, "user", "Earlier question");
      fake.addMessage(thread.id, "assistant", "Earlier answer", "tutor");
    });
    expect(await within(await log()).findByText("Earlier answer")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Conversation options" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Reply as" }), "coach");
    expect(within(await log()).getByText("Earlier question")).toBeTruthy();
    expect(within(await log()).getByText("Earlier answer")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Close Conversation options" }));
    await user.type(screen.getByLabelText("Message"), "Plan my week");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(fake.requests("POST", "/threads/")).toHaveLength(1));
    expect(fake.requests("POST", "/threads/")[0].body?.role).toBe("coach");
    expect(within(await log()).getByText("Earlier answer")).toBeTruthy();
  });

  it("keeps answering in the role the conversation last used after a refresh", async () => {
    openThread((fake, { thread }) => {
      fake.addMessage(thread.id, "user", "Plan my week");
      fake.addMessage(thread.id, "assistant", "Three blocks of study.", "coach");
    });
    await within(await log()).findByText("Three blocks of study.");
    await userEvent.click(screen.getByRole("button", { name: "Conversation options" }));
    await waitFor(() => expect((screen.getByRole("combobox", { name: "Reply as" }) as HTMLSelectElement).value).toBe("coach"));
  });

  it("reconnects after the last sequence without reposting the message", async () => {
    const user = userEvent.setup();
    const { fake } = openThread();
    await user.type(await screen.findByLabelText("Message"), "Why randomise timeouts?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
    const turn = fake.lastTurn()!;
    fake.emit(turn.id, "text_delta", { text: "To avoid " });
    await within(await log()).findByText(/To avoid/);
    fake.dropConnections(turn.id);

    await waitFor(() => expect(fake.requests("GET", `/turns/${turn.id}/events`)).toHaveLength(2));
    expect(fake.requests("GET", `/turns/${turn.id}/events`)[1].path).toContain("after_seq=2");
    fake.emit(turn.id, "text_delta", { text: "split votes." });
    fake.emit(turn.id, "completed", { message_id: "m-final", text: "To avoid split votes.", cost: { status: "demo", microusd: 0 } });
    expect(await within(await log()).findByText("To avoid split votes.")).toBeTruthy();
    expect(fake.requests("POST", "/threads/")).toHaveLength(1);
  });

  it("resumes a reply that was still running when the page loaded", async () => {
    let turnId = "";
    const { fake } = openThread((fake, { thread }) => {
      const created = fake.fetch(`/api/v1/threads/${thread.id}/turns`, {
        method: "POST", headers: { "X-Assistant-Request": "1" }, body: JSON.stringify({ text: "Still going?", request_id: "r-1" }),
      });
      void created.then((r) => r.json()).then((body) => { turnId = body.turn_id; fake.emit(turnId, "text_delta", { text: "Partly written" }); });
    });
    expect(await within(await log()).findByText(/Partly written/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stop" })).toBeTruthy();
    fake.emit(turnId, "completed", { message_id: "m9", text: "Partly written, now done.", cost: { status: "demo", microusd: 0 } });
    expect(await within(await log()).findByText("Partly written, now done.")).toBeTruthy();
    expect(fake.requests("POST", "/threads/")).toHaveLength(1);
  });

  it("shows a failed reply with what arrived and lets the owner send again", async () => {
    const user = userEvent.setup();
    const { fake } = openThread();
    await user.type(await screen.findByLabelText("Message"), "Try this");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
    const turn = fake.lastTurn()!;
    fake.emit(turn.id, "tool_activity", { call_id: "c1", name: "search_sources", summary: "Searching your sources", state: "running" });
    fake.emit(turn.id, "text_delta", { text: "Partial" });
    fake.emit(turn.id, "error", { code: "provider_failed", message: "The model provider stopped responding.", retryable: true, message_id: null });
    expect(await within(await log()).findByText("The model provider stopped responding.")).toBeTruthy();
    expect(within(await log()).getByText("Reply failed")).toBeTruthy();
    expect(within(await log()).getByText("Searching your sources")).toBeTruthy();
    expect(within(await log()).getByText(/Partial/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Send" })).toBeTruthy();
  });

  it("stop keeps the text that already arrived", async () => {
    const user = userEvent.setup();
    const { fake } = openThread();
    await user.type(await screen.findByLabelText("Message"), "Long answer please");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
    fake.emit(fake.lastTurn()!.id, "text_delta", { text: "First part" });
    await within(await log()).findByText(/First part/);
    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(await within(await log()).findByText(/Stopped/)).toBeTruthy();
    expect(within(await log()).getByText(/First part/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Send" })).toBeTruthy();
  });
  it("shows work proposed in a reply as a suggestion until it's accepted", async () => {
    const user = userEvent.setup();
    const { fake } = openThread((fake, ids) => {
      fake.addMessage(ids.thread.id, "user", "How do I practise this?");
      const reply = fake.addMessage(ids.thread.id, "assistant", "Try sketching a split vote.", "coach");
      fake.actions.push(sampleAction({ id: "a9", workspace_id: ids.workspace.id, origin_message_id: reply.id }));
    });
    const card = await within(await log()).findByRole("article", { name: /split-vote timeline/ });
    await user.click(within(card).getByRole("button", { name: "Accept" }));
    expect((await within(card).findByRole("status")).textContent).toMatch(/Accepted/);
    expect(fake.actions[0].state).toBe("accepted");
  });
});
