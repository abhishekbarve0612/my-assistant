// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { DsaSession } from "../../../api/dsa";
import * as dsaApi from "../../../api/dsa";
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

it("collapses phone practice tools without unmounting notes or the chat draft", async () => {
  setup();
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
  const summary = await screen.findByText("Practice and editor tools");
  const tools = summary.closest("details")!;
  expect(tools.open).toBe(false);
  const composer = await screen.findByRole("textbox", { name: "Message" });
  await userEvent.type(composer, "Keep my approach");
  await userEvent.click(summary);
  await userEvent.click(await screen.findByText("My notes"));
  const notes = screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement;
  await userEvent.type(notes, "Keep my working notes");
  await userEvent.click(summary);
  await waitFor(() => expect(tools.open).toBe(false));
  expect(screen.getByRole("textbox", { name: "Message" })).toBe(composer);
  expect((composer as HTMLTextAreaElement).value).toBe("Keep my approach");
  await userEvent.click(summary);
  expect(screen.getByLabelText("Notes for this problem")).toBe(notes);
  expect(notes.value).toBe("Keep my working notes");
});

it("keeps the interview clock visible while phone practice tools are collapsed", async () => {
  const interview = { id: "timed-one", state: "running", remaining_seconds: 180, hint_policy: "none", events: [], hints_used: 0 } as unknown as InterviewSession;
  setup({ mode: "interview", style: "real", interview_session_id: interview.id, interview });
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
  const timer = await screen.findByRole("timer", { name: "Practice time left" });
  expect(timer.textContent).toBe("3:00");
  expect(timer.closest("details")!.open).toBe(false);
  expect((await screen.findByRole("textbox", { name: "Message" }) as HTMLTextAreaElement).disabled).toBe(false);
});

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

it("completes Java in the workbench and displays a predicted counterexample", async () => {
  const load = vi.spyOn(dsaApi, "getDsaCodeReview").mockResolvedValue(null);
  const submit = vi.spyOn(dsaApi, "startDsaCodeReview").mockResolvedValue({
    id: "review-1", code: "Arrays.sort(", state: "succeeded", message: null,
    report: {
      verdict: "issues_found", summary: "The sort call is incomplete.", time: "Unknown", space: "Unknown",
      issues: [{ line: 1, kind: "syntax", detail: "The call is missing its argument." }],
      cases: [{ example: 0, input: "[1]", expected: "1", predicted: "Incomplete expression", outcome: "mismatch", why: "The call is incomplete." }],
    },
  });
  try {
    setup();
    await userEvent.click(await screen.findByRole("button", { name: "Open code editor" }));
    const editor = screen.getByRole("textbox", { name: "Solution code" }) as HTMLTextAreaElement;
    await waitFor(() => expect(editor.value).toContain("findMaxConsecutiveOnes"));
    await userEvent.clear(editor);
    await userEvent.type(editor, "Arrays.so{Enter}");
    expect(editor.value).toBe("Arrays.sort(");
    await userEvent.click(screen.getByRole("button", { name: "Submit code" }));
    await screen.findByText("Potential issues found");
    expect(submit).toHaveBeenCalledWith("session-one", "Arrays.sort(", expect.any(String), expect.any(AbortSignal));
    expect(screen.getByText(/Predicted mismatch/)).toBeTruthy();
    await userEvent.type(editor, "nums)");
    expect(screen.getByText(/report is for an earlier version/)).toBeTruthy();
  } finally { load.mockRestore(); submit.mockRestore(); }
});

it("keeps the review beside chat and reveals the clue separately from the input", async () => {
  const initial: dsaApi.DsaCodeReview = {
    id: "review-one", state: "succeeded", code: "return 1;", report: null, message: null,
    guided: { verdict: "issues_found", has_case: true, level: 0, clue: null, input: null,
      trace: null, earlier_help: false, guesses: [] },
  };
  const load = vi.spyOn(dsaApi, "getDsaCodeReview").mockResolvedValue(initial);
  const reveal = vi.spyOn(dsaApi, "revealDsaCodeReview").mockResolvedValue({ ...initial,
    guided: { ...initial.guided!, level: 1, clue: "Check the boundary." },
  });
  try {
    setup();
    await userEvent.click(await screen.findByRole("button", { name: "Open code editor" }));
    expect(screen.getByRole("textbox", { name: "Message" })).toBeTruthy();
    await userEvent.click(await screen.findByRole("button", { name: "Reveal a clue" }));
    await screen.findByText(/Check the boundary/);
    expect(reveal).toHaveBeenCalledWith("session-one", "review-one", 1, expect.any(String), expect.any(AbortSignal));
    expect(screen.getByRole("button", { name: "Reveal failing input" })).toBeTruthy();
    expect(screen.queryByText("Predicted failing input")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Close editor" }));
    expect(screen.queryByRole("textbox", { name: "Solution code" })).toBeNull();
    expect(screen.getByLabelText("Try a case")).toBeTruthy();
  } finally { load.mockRestore(); reveal.mockRestore(); }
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

it("shows recorded statement help while the recap is still being prepared", async () => {
  setup({
    state: "ended", recap_state: "pending",
    events: [{
      id: 1, kind: "hint", step: 2, category: "approach:question",
      detail: "Consecutive applies to neighboring positions.",
      data: { statement_action: "clarification" }, after_ordinal: 1, at: "2026-11-22T07:00:00Z",
    }],
  });
  await screen.findByRole("heading", { name: "Practice recap" });
  expect(screen.getByRole("heading", { name: "Problem statement" })).toBeTruthy();
  expect(screen.getByText("Clarification")).toBeTruthy();
  expect(screen.getByText(/Consecutive applies to neighboring positions/)).toBeTruthy();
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
  if (!screen.queryByRole("link", { name: "Library" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("link", { name: "Library" }));
  await screen.findByRole("heading", { name: "Saved reading", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Algorithms/ }));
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

const guardedTutor = { controls: { guarded_skip: true }, steps: [
  { number: 1, key: "read", title: "Read", state: "current" },
  { number: 2, key: "key_points", title: "Key points", state: "open" },
] } as Partial<DsaSession>;
it("skips only the displayed step using a retained request and event precondition", async () => {
 const { fake } = setup(guardedTutor);
 await screen.findByText("Step 1 of 11 · Read");
 await userEvent.click(screen.getByRole("button",{name:"Skip current step"}));
 await screen.findByText("Step 2 of 11 · Key points");
 const writes=fake.requests("POST","/dsa/sessions/session-one/step");
 expect(writes).toHaveLength(1);
 expect(writes[0].body).toMatchObject({action:"skip",expected_step:1,expected_event_id:0});
 expect(typeof writes[0].body?.request_id).toBe("string");
});
it("reconciles a lost skip response without skipping the next step", async()=>{
 const { fake } = setup(guardedTutor); await screen.findByText("Step 1 of 11 · Read");
 const original=globalThis.fetch; let lost=false;
 vi.stubGlobal("fetch",async (url:RequestInfo|URL,init?:RequestInit)=>{
   const result=await original(url,init);
   if(!lost && String(url).endsWith("/step") && init?.method==="POST") {lost=true;throw new TypeError("Lost response");}
   return result;
 });
 await userEvent.click(screen.getByRole("button",{name:"Skip current step"}));
 await screen.findByText("Step 2 of 11 · Key points");
 expect(fake.requests("POST","/dsa/sessions/session-one/step")).toHaveLength(1);
 expect(fake.dsa.sessions[0].events.filter(e=>e.kind==="skip")).toHaveLength(1);
 await waitFor(()=>expect(screen.queryByText("I've checked the saved record")).toBeNull());
});
it("refreshes a step changed elsewhere without applying a stale skip",async()=>{
 const { fake }=setup(guardedTutor);await screen.findByText("Step 1 of 11 · Read");
 fake.dsa.sessions[0].step=2;
 fake.dsa.sessions[0].steps=[{number:1,key:"read",title:"Read",state:"done"},{number:2,key:"key_points",title:"Key points",state:"current"}];
 await userEvent.click(screen.getByRole("button",{name:"Skip current step"}));
 await screen.findByText("Step 2 of 11 · Key points");
 expect(fake.dsa.sessions[0].events.filter(e=>e.kind==="skip")).toHaveLength(0);
 expect(fake.requests("POST","/dsa/sessions/session-one/step")).toHaveLength(1);
});

it("matches a lost note save by its receipt, without repeating the append",async()=>{
 const {fake}=setup({controls:{owner_receipts:true}}); await screen.findByText("Step 1 of 11 · Read");
 await userEvent.click(screen.getByText("My notes"));
 await userEvent.type(screen.getByLabelText("Notes for this problem"),"Keep this exact note");
 const original=globalThis.fetch;let lost=false;
 vi.stubGlobal("fetch",async(url:RequestInfo|URL,init?:RequestInit)=>{
  const response=await original(url,init);
  if(!lost&&String(url).endsWith("/notes")&&init?.method==="POST"){lost=true;throw new TypeError("Lost response");}
  return response;
 });
 await userEvent.click(screen.getByRole("button",{name:"Save notes"}));
 await waitFor(()=>expect((screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement).value).toBe(""));
 const writes=fake.requests("POST","/dsa/sessions/session-one/notes");expect(writes).toHaveLength(1);
 expect(typeof writes[0].body?.request_id).toBe("string");
 expect(fake.dsa.sessions[0].events.filter(e=>e.kind==="note")).toHaveLength(1);
 expect(fake.dsa.sessions[0].events.at(-1)?.data.request_id).toBe(writes[0].body?.request_id);
});
it("does not mistake identical text from another write for its own receipt",async()=>{
 const {fake}=setup({controls:{owner_receipts:true}});await screen.findByText("Step 1 of 11 · Read");
 await userEvent.click(screen.getByText("My notes"));await userEvent.type(screen.getByLabelText("Notes for this problem"),"Same note text");
 const original=globalThis.fetch;
 vi.stubGlobal("fetch",async(url:RequestInfo|URL,init?:RequestInit)=>{
  if(String(url).endsWith("/notes")&&init?.method==="POST"){
   fake.dsa.sessions[0].events.push({id:1,kind:"note",detail:"Same note text",category:null,step:1,at:fake.now(),after_ordinal:0,data:{request_id:"another-device"}});
   throw new TypeError("Lost response");
  }
  return original(url,init);
 });
 await userEvent.click(screen.getByRole("button",{name:"Save notes"}));
 await screen.findByText("I've checked the saved record");
 expect((screen.getByLabelText("Notes for this problem") as HTMLTextAreaElement).value).toBe("Same note text");
});
