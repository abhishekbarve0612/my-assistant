// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { DsaSession } from "../../../api/dsa";
import type { InterviewSession } from "../../../api/contracts";
import { renderApp } from "../../../testing";
import type { FakeOptions } from "../../../api/fake";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function setup(overrides: Partial<DsaSession> = {}, options: FakeOptions = {}) {
  return renderApp("/", options, (fake) => {
    const workspace = fake.addWorkspace("Algorithms"); const problem = fake.dsa.addProblem();
    const thread = fake.addThread(workspace.id, "Practice: 485", overrides.mode === "interview" ? "interviewer" : "dsa_tutor");
    fake.addMessage(thread.id, "assistant", "Tell me what the problem asks.", thread.role);
    const session: DsaSession = { id: "session-one", workspace_id: workspace.id, thread_id: thread.id, problem, mode: "tutor", style: null, guidance: "ask_first", pen_paper: false, language: "java", state: "active", step: 1,
      steps: [{ number: 1, key: "read", title: "Read", state: "current" }], events: [], cases: [], flags: [], brief_state: "no_model", brief: null, recap_state: "none", recap: null, interview_session_id: null, created_at: fake.now(), ended_at: null, ...overrides };
    fake.dsa.sessions.push(session);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
}

it("shows tutor progress, keeps Skip unavailable, and locks the session role", async () => {
  const { fake } = setup();
  await screen.findByText("Step 1 of 11 · Read");
  expect((screen.getByRole("button", { name: "Skip current step" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole("group", { name: "Reply as" })).toBeNull();
  await userEvent.type(await screen.findByLabelText("Message"), "It asks for the longest run.");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.requests("POST", "/threads/")[0].body?.role).toBe("dsa_tutor"));
});

it("saves notes explicitly and labels code as not run here", async () => {
  const { fake } = setup();
  await userEvent.click(await screen.findByText("My notes"));
  await userEvent.type(screen.getByLabelText("Notes for this problem"), "Return a length, not indices.");
  await userEvent.click(screen.getByRole("button", { name: "Save notes" }));
  await waitFor(() => expect(fake.dsa.sessions[0].events.at(-1)?.detail).toBe("Return a length, not indices."));
  await waitFor(() => expect((screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement).value).toBe(""));
  await userEvent.click(screen.getByText("Code and reported verdict"));
  await screen.findByText("Submitted · not run here");
});

it("hides the reported-verdict picker for pen-and-paper practice", async () => {
  setup({ pen_paper: true });
  await userEvent.click(await screen.findByText("Written solution and trace"));
  expect(screen.queryByLabelText("LeetCode verdict you reported")).toBeNull();
  expect(screen.queryByText("Array")).toBeNull();
});

it("finishes an expired interview explicitly without queuing a recap on read", async () => {
  const interview = { id: "interview-one", state: "ended", remaining_seconds: 0, end_reason: "timebox", hint_policy: "on_request", events: [], hints_used: 0 } as unknown as InterviewSession;
  const { fake } = setup({ mode: "interview", style: "real", interview_session_id: interview.id, interview });
  const finish = await screen.findByRole("button", { name: "Finish practice" });
  expect(screen.queryByLabelText("Message")).toBeNull();
  expect(fake.requests("POST", "/dsa/sessions/session-one/end")).toHaveLength(0);
  await userEvent.click(finish);
  await userEvent.click(screen.getByRole("button", { name: "Finish and prepare recap" }));
  await screen.findByRole("heading", { name: "Practice recap" });
  expect(fake.dsa.sessions[0].state).toBe("ended");
  expect(screen.getAllByText("Not assessed")).toHaveLength(3);
});

it("anchors live flags to a stored message ordinal", async () => {
  setup({ mode: "interview", style: "live", flags: [{ category: "reasoning_gap", note: "Explain why the work is linear.", at: "2026-10-24T04:00:00Z", after_ordinal: 1 }] });
  await waitFor(() => expect(screen.getByText("Explain why the work is linear.").closest(".dsa-flag")?.previousElementSibling?.getAttribute("aria-label")).toBe("Interviewer"));
});

it("keeps live feedback visible when the server omits message ordinals", async () => {
  const { fake } = setup({ mode: "interview", style: "live", flags: [{ category: "reasoning_gap", note: "Give a reason for the bound.", at: "2026-10-24T04:00:00Z", after_ordinal: 1 }] });
  fake.messages.forEach((message) => { delete message.ordinal; });
  await screen.findByText("Give a reason for the bound.");
  expect(screen.getByRole("region", { name: "Live interview feedback" })).toBeTruthy();
  expect(screen.getByText("Feedback without a loaded message position")).toBeTruthy();
});

it("keeps a message draft while failed practice reads close chat and evidence", async () => {
  const { fake } = setup();
  await userEvent.type(await screen.findByLabelText("Message"), "My unsent approach");
  await userEvent.click(screen.getByText("My notes"));
  await userEvent.type(screen.getByLabelText("Notes for this problem"), "My local notes");
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).includes("/dsa/threads/")) throw new TypeError("connection lost");
    return fake.fetch(url, init);
  });
  await userEvent.click(screen.getByRole("button", { name: "Refresh practice" }));
  await screen.findByText(/Couldn't confirm the current practice status/);
  expect(screen.queryByLabelText("Message")).toBeNull();
  expect(screen.getByRole("button", { name: "Save notes" }).matches(":disabled")).toBe(true);
  vi.stubGlobal("fetch", fake.fetch);
  await userEvent.click(screen.getByRole("button", { name: "Refresh practice" }));
  expect((await screen.findByLabelText("Message") as HTMLTextAreaElement).value).toBe("My unsent approach");
  expect((screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement).value).toBe("My local notes");
});

it("closes chat while a session evidence write needs reconciliation", async () => {
  const { fake } = setup();
  await userEvent.type(await screen.findByLabelText("Message"), "An approach I will send later");
  await userEvent.click(screen.getByText("My notes"));
  await userEvent.type(screen.getByLabelText("Notes for this problem"), "Local note");
  fake.failNext("POST /dsa/sessions/session-one/notes", { network: true });
  await userEvent.click(screen.getByRole("button", { name: "Save notes" }));
  await screen.findByText("Check the saved practice action before continuing. Your draft is kept.");
  expect(screen.queryByLabelText("Message")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "I've checked the saved record" }));
  expect((await screen.findByLabelText("Message") as HTMLTextAreaElement).value).toBe("An approach I will send later");
});

it("locks session actions while the initial chat-send response is still pending", async () => {
  const { fake } = setup();
  await userEvent.type(await screen.findByLabelText("Message"), "It asks for the longest run");
  let finish: (() => void) | undefined;
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/turns") && init?.method === "POST") await new Promise<void>((resolve) => { finish = resolve; });
    return fake.fetch(url, init);
  });
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(screen.getByRole("button", { name: "End practice" }).matches(":disabled")).toBe(true);
  await act(async () => { finish?.(); });
});

it("keeps session actions locked when a chat send cannot be confirmed", async () => {
  const { fake } = setup();
  await userEvent.type(await screen.findByLabelText("Message"), "Keep this answer pending");
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/turns") && init?.method === "POST") throw new TypeError("lost response");
    return fake.fetch(url, init);
  });
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText(/Couldn't confirm your message was sent/);
  expect(screen.getByRole("button", { name: "End practice" }).matches(":disabled")).toBe(true);
});

it("does not leak real-interview flags through streamed tool activity", async () => {
  const interview = { id: "interview-one", state: "running", remaining_seconds: 2400, hint_policy: "on_request", events: [] } as unknown as InterviewSession;
  const { fake } = setup({ mode: "interview", style: "real", interview, interview_session_id: interview.id }, { replies: "manual" });
  await userEvent.type(await screen.findByLabelText("Message"), "I would scan the array.");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  act(() => fake.emit(fake.lastTurn()!.id, "tool_activity", { call_id: "f1", name: "raise_flag", state: "done", summary: "Flag: jumped to code" }));
  act(() => {
    fake.emit(fake.lastTurn()!.id, "tool_activity", { call_id: "j1", name: "record_check", state: "done", summary: "Judged reasoning" });
    fake.emit(fake.lastTurn()!.id, "completed", { message_id: "finished-interview-reply", text: "Continue with your approach.", cost: { status: "demo", microusd: 0 } });
  });
  await screen.findByText("Continue with your approach.");
  expect(screen.queryByText("Flag: jumped to code")).toBeNull();
  expect(screen.queryByText("Judged reasoning")).toBeNull();
});

it("recovers an unconfirmed DSA-role message across navigation", async () => {
  const { fake } = setup();
  await screen.findByText("Step 1 of 11 · Read");
  const thread = fake.dsa.sessions[0].thread_id;
  fake.failNext(`POST /threads/${thread}/turns`, { network: true });
  fake.failNext(`POST /threads/${thread}/turns`, { network: true });
  await userEvent.type(screen.getByLabelText("Message"), "Keep this DSA answer.");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByRole("button", { name: "Retry unconfirmed message" });
  await userEvent.click(screen.getByRole("link", { name: "Library" }));
  await screen.findByRole("heading", { name: "Library", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Algorithms" }));
  await userEvent.click(await screen.findByRole("button", { name: "Retry unconfirmed message" }));
  await waitFor(() => expect(fake.requests("POST", `/threads/${thread}/turns`)).toHaveLength(3));
  const attempts = fake.requests("POST", `/threads/${thread}/turns`);
  expect(attempts[2].body).toEqual(attempts[0].body);
});

it("retains an oversized notes draft and prevents saving it", async () => {
  const { fake } = setup();
  await userEvent.click(await screen.findByText("My notes"));
  fireEvent.change(screen.getByLabelText("Notes for this problem"), { target: { value: "n".repeat(4001) } });
  expect((screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement).value).toHaveLength(4001);
  expect((screen.getByRole("button", { name: "Save notes" }) as HTMLButtonElement).disabled).toBe(true);
  expect(fake.requests("POST", "/dsa/sessions/session-one/notes")).toHaveLength(0);
});

it("keeps local notes editable while a linked interview is paused", async () => {
  const interview = { id: "interview-one", state: "paused", remaining_seconds: 1000, hint_policy: "on_request", events: [] } as unknown as InterviewSession;
  setup({ mode: "interview", style: "real", interview, interview_session_id: interview.id });
  await userEvent.click(await screen.findByText("My notes"));
  const input = screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement;
  expect(input.readOnly).toBe(false);
  await userEvent.type(input, "Keep thinking while paused.");
  expect(input.value).toBe("Keep thinking while paused.");
  expect((screen.getByRole("button", { name: "Save notes" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByLabelText("Message")).toBeNull();
});

it("gives notes exclusive dictation ownership and ignores late chat speech", async () => {
  const engines: { abort: () => void; onresult: ((event: unknown) => void) | null }[] = [];
  vi.stubGlobal("SpeechRecognition", class {
    onstart: (() => void) | null = null; onend = null; onerror = null; onresult: ((event: unknown) => void) | null = null;
    abort = vi.fn(); start() { this.onstart?.(); } stop() {}
    constructor() { engines.push(this); }
  });
  setup();
  await userEvent.click(await screen.findByRole("button", { name: "Dictate" }));
  const late = engines[0].onresult;
  await userEvent.click(screen.getByText("My notes"));
  await userEvent.click(screen.getByRole("button", { name: "Dictate notes" }));
  expect(engines[0].abort).toHaveBeenCalledTimes(1);
  act(() => {
    late?.({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "Late words" } }] });
    engines[1].onresult?.({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "Only in notes" } }] });
  });
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("");
  expect((screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement).value).toBe("Only in notes");
});

it("stops read-aloud before notes dictation claims the microphone", async () => {
  const speak = vi.fn(); const cancel = vi.fn();
  vi.stubGlobal("SpeechSynthesisUtterance", class { onend = null; onerror = null; rate = 1; lang = ""; constructor(public text: string) {} });
  vi.stubGlobal("speechSynthesis", { speak, cancel, getVoices: () => [] });
  vi.stubGlobal("SpeechRecognition", class { onstart: (() => void) | null = null; onend = null; onerror = null; onresult = null; start() { this.onstart?.(); } stop() {} abort() {} });
  const { fake } = setup(); fake.voice.settings.enabled = true;
  await userEvent.click(await screen.findByRole("button", { name: "Read aloud" }));
  await waitFor(() => expect(speak).toHaveBeenCalledTimes(1));
  const before = cancel.mock.calls.length;
  await userEvent.click(screen.getByText("My notes"));
  await userEvent.click(screen.getByRole("button", { name: "Dictate notes" }));
  expect(cancel.mock.calls.length).toBe(before + 1);
});
