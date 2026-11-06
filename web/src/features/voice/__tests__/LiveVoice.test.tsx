// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";
import { speechAudioCache } from "../audioCache";
import type { FakeServer } from "../../../api/fake";

// The microphone is the one part a test can't open: frames are pushed by hand instead.
const mic = vi.hoisted(() => ({ onFrame: null as ((frame: Float32Array) => void) | null, stopped: 0, refuse: false }));
vi.mock("../microphone", async (original) => ({
  ...(await original<typeof import("../microphone")>()),
  liveSupported: () => true,
  newAudioContext: () => ({ close: async () => undefined }),
  unlockedAudio: () => new Audio(),
  openMicrophone: async (_context: unknown, onFrame: (frame: Float32Array) => void) => {
    if (mic.refuse) throw new DOMException("denied", "NotAllowedError");
    mic.onFrame = onFrame;
    return { stop: () => { mic.stopped++; mic.onFrame = null; } };
  },
}));

const FRAME = 320; // 20 ms at 16 kHz
const frame = (level: number) => Float32Array.from({ length: FRAME }, (_, i) => (i % 2 ? -level : level));
function say(ms: number, level = 0.2) { act(() => { for (let t = 0; t < ms; t += 20) mic.onFrame?.(frame(level)); }); }
function quiet(ms: number) { say(ms, 0.001); }

let now = 0;
let played: string[] = [];
let holdPlayback = false;
beforeEach(() => {
  speechAudioCache.clear(); now = 0; played = []; holdPlayback = false; mic.onFrame = null; mic.stopped = 0; mic.refuse = false;
  vi.spyOn(performance, "now").mockImplementation(() => now);
  // Audio "plays" instantly and ends on the next tick.
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    played.push(this.src);
    if (!holdPlayback) setTimeout(() => this.onended?.(new Event("ended")), 5);
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
  URL.createObjectURL = vi.fn(() => `blob:${played.length}`);
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function open(options: { reachable?: boolean; interrupt?: boolean; interview?: boolean; replyDelayMs?: number; manual?: boolean } = {}) {
  const requests: { path: string; body: unknown }[] = [];
  let server!: FakeServer;
  renderApp(options.interview ? "/interview" : "/", { replyDelayMs: options.replyDelayMs ?? 5, replies: options.manual ? "manual" : "auto" }, (fake) => {
    server = fake;
    if (options.interview) {
      fake.addWorkspace("Interviews"); fake.interview.addQuestion("Explain a queue", "dsa"); fake.interview.addQuestion("Explain a stack", "dsa");
    }
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings = { ...fake.voice.settings, enabled: true, live_interrupt: options.interrupt ?? true };
    const reachable = options.reachable ?? true;
    fake.voice.server = { configured: reachable, reachable, voices: [], fallback: reachable ? null : "browser" };
    fake.voice.transcript = "What is a mutex";
    if (!options.interview) return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input).replace(/^.*\/api\/v1/, "");
    requests.push({ path, body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body });
    return original(input, init);
  });
  return { requests, fake: server };
}

it("listens, sends what was said when you pause, speaks the reply as it streams, then listens again", async () => {
  const user = userEvent.setup();
  const { requests } = open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  const panel = await screen.findByRole("region", { name: "Live voice" });
  expect(within(panel).getByRole("status").textContent).toBe("Listening…");
  expect(screen.queryByLabelText("Message")).toBeNull();

  quiet(400); say(700);
  expect(within(panel).getByText("Hearing you…")).toBeTruthy();
  quiet(1500);
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(true));
  const turn = requests.find((r) => r.path.endsWith("/turns"))!;
  expect(turn.body).toMatchObject({ text: "What is a mutex", spoken: true });
  // About 0.7 s of speech, for interview delivery notes.
  expect((turn.body as { spoken_seconds: number }).spoken_seconds).toBeCloseTo(0.7, 0);
  const transcribe = requests.find((r) => r.path === "/voice/transcribe")!;
  expect(((transcribe.body as FormData).get("audio") as File).type).toBe("audio/wav");

  // The transcript stays in the conversation, and the reply is spoken in pieces.
  expect(await screen.findByText("What is a mutex")).toBeTruthy();
  await waitFor(() => expect(within(screen.getByRole("region", { name: "Live voice" })).getByText("Listening…")).toBeTruthy(), { timeout: 3000 });
  const spoken = requests.filter((r) => r.path === "/voice/speak").map((r) => (r.body as { text: string }).text);
  expect(spoken.length).toBeGreaterThan(1);
  expect(spoken.join(" ")).toContain("Demo reply as your");
  expect(played.length).toBeGreaterThan(1);
});

it("ends on 'stop listening' without sending it, and returns the message box", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open();
  fake.voice.transcript = "Stop listening.";
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  say(600); quiet(1500);
  await waitFor(() => expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull());
  expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(false);
  expect(screen.getByLabelText("Message")).toBeTruthy();
  expect(mic.stopped).toBe(1);
});

it("turns itself off after the quiet time, with a warning first", async () => {
  const user = userEvent.setup();
  open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  now = 27_000; quiet(100);
  expect(await screen.findByText(/Turning off in \d+ s unless you speak/)).toBeTruthy();
  now = 36_000;
  expect(await screen.findByText(/Live voice turned off after a quiet spell/)).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull();
});

it("ignores a click too short to be speech", async () => {
  const user = userEvent.setup();
  const { requests } = open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  quiet(300); say(160); quiet(1600);
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(requests.some((r) => r.path === "/voice/transcribe")).toBe(false);
  expect(screen.getByText("Listening…")).toBeTruthy();
});

it("is offered only with the local speech server, which writes down what you say", async () => {
  open({ reachable: false });
  expect(await screen.findByText("Browser read-aloud")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Start live voice" })).toBeNull();
});

it("explains a refused microphone and keeps the message box", async () => {
  const user = userEvent.setup();
  open();
  mic.refuse = true;
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  expect(await screen.findByText(/Live voice needs the microphone/)).toBeTruthy();
  expect(screen.getByLabelText("Message")).toBeTruthy();
});

it("stops a reply when you start talking over it, and listens", async () => {
  const user = userEvent.setup();
  const { requests } = open({ replyDelayMs: 40 });
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  holdPlayback = true;
  say(600); quiet(1500);
  await screen.findByText("Speaking…");
  expect(screen.getByRole("button", { name: "Interrupt" })).toBeTruthy();
  say(400, 0.3);
  await waitFor(() => expect(requests.some((r) => /\/turns\/[^/]+\/stop$/.test(r.path))).toBe(true));
  expect(screen.getByText("Hearing you…")).toBeTruthy();
});

it("with interrupting by voice off, talking over a reply doesn't stop it", async () => {
  const user = userEvent.setup();
  const { requests } = open({ replyDelayMs: 40, interrupt: false });
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  holdPlayback = true;
  say(600); quiet(1500);
  await screen.findByText("Speaking…");
  say(600, 0.3);
  expect(requests.some((r) => r.path.endsWith("/stop"))).toBe(false);
  await user.click(screen.getByRole("button", { name: "Interrupt" }));
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/stop"))).toBe(true));
});

it("reads the interview question aloud and takes 'next question' as a control", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open({ interview: true });
  await user.click(await screen.findByRole("button", { name: "Start interview" }));
  await screen.findByRole("timer");
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await waitFor(() => expect(requests.some((r) => r.path === "/voice/speak")).toBe(true));
  const first = (requests.find((r) => r.path === "/voice/speak")!.body as { text: string }).text;
  expect(first).toMatch(/^Question 1\. Explain a (queue|stack)/);
  await screen.findByText("Listening…");
  fake.voice.transcript = "Next question, please.";
  say(600); quiet(2500);
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/next"))).toBe(true));
  await waitFor(() => expect(requests.filter((r) => r.path === "/voice/speak").map((r) => (r.body as { text: string }).text)).toContainEqual(expect.stringMatching(/^Question 2\./)));
  expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(false);
});

it("ends live voice when the interview is paused by voice", async () => {
  const user = userEvent.setup();
  const { fake } = open({ interview: true });
  await user.click(await screen.findByRole("button", { name: "Start interview" }));
  await screen.findByRole("timer");
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByText("Listening…");
  fake.voice.transcript = "Pause the interview.";
  say(600); quiet(2500);
  expect(await screen.findByText(/Live voice stopped\. The interview is paused/)).toBeTruthy();
  expect(await screen.findByRole("button", { name: "Resume" })).toBeTruthy();
});

it("ends the turn after a short pause when the sentence is finished", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open();
  fake.voice.transcript = "What is a mutex and when do I need one?";
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  quiet(400); say(900); quiet(600);
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(true));
  expect(requests.find((r) => r.path.endsWith("/turns"))!.body).toMatchObject({ text: "What is a mutex and when do I need one?" });
});

it("waits out the full pause when the words lead on", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open();
  fake.voice.transcript = "So a mutex is like a lock and";
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  quiet(400); say(900); quiet(600);
  await waitFor(() => expect(requests.filter((r) => r.path === "/voice/transcribe").length).toBeGreaterThan(0));
  await new Promise((r) => setTimeout(r, 300));
  expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(false);
  quiet(900);
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(true));
});

it("sends directly typed or dictated text and speaks the reply", async () => {
  const user = userEvent.setup();
  const { requests } = open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  const input = await screen.findByRole("textbox", { name: "Spoken turn text" });
  await user.type(input, "What is dynamic programming?{Enter}");
  await waitFor(() => expect(requests.some((r) => r.path.endsWith("/turns"))).toBe(true));
  expect(requests.find((r) => r.path.endsWith("/turns"))!.body).toMatchObject({
    text: "What is dynamic programming?",
    spoken: true,
  });
});


it("waits for the old terminal SSE after stop acknowledgement before sending a typed replacement", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open({ manual: true });
  holdPlayback = true;
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "Original{Enter}");
  await waitFor(() => expect(fake.lastTurn()).toBeTruthy());
  const old = fake.lastTurn()!;
  act(() => fake.emit(old.id, "text_delta", { text: "A complete sentence. " }));
  await screen.findByText("Speaking…");
  const originalFetch = globalThis.fetch;
  let stopRequested = false;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith(`/turns/${old.id}/stop`)) {
      stopRequested = true;
      return new Response(JSON.stringify({ ok: true, turn_id: old.id, state: "stopped" }), { headers: { "Content-Type": "application/json" } });
    }
    return originalFetch(input, init);
  });
  await user.type(screen.getByRole("textbox", { name: "Spoken turn text" }), "Replacement{Enter}");
  await waitFor(() => expect(stopRequested).toBe(true));
  expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(1);
  act(() => fake.emit(old.id, "stopped", { text: "A complete sentence.", message_id: "old-reply" }));
  await waitFor(() => expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(2));
  expect(requests.filter(r => r.path.endsWith("/turns"))[1].body).toMatchObject({ text: "Replacement", spoken: true });
  holdPlayback = false;
  act(() => fake.emit(fake.lastTurn()!.id, "completed", { text: "Replacement answer.", message_id: "new-reply" }));
  await screen.findByText("Listening…");
  expect(requests.filter(r => r.path === "/voice/speak").map(r => (r.body as {text:string}).text)).toContain("Replacement answer.");
});

it("keeps rejected live text recoverable without a thinking loop or an automatic retry", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  const thread = fake.threads[0];
  fake.failNext(`POST /threads/${thread.id}/turns`, { status: 422, code: "budget_blocked", message: "Budget blocked" });
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "Keep my question{Enter}");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull());
  expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(1);
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  expect((await screen.findByRole("textbox", { name: "Spoken turn text" }) as HTMLInputElement).value).toBe("Keep my question");
});

it("retains live and ordinary drafts separately across End and resets idle while typing", async () => {
  const user = userEvent.setup();
  open();
  await user.type(await screen.findByLabelText("Message"), "Ordinary draft");
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  now = 34_000;
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "Live draft");
  now = 36_000;
  await new Promise(r => setTimeout(r, 160));
  expect(screen.getByRole("region", { name: "Live voice" })).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "End live voice" }));
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Ordinary draft");
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  expect((await screen.findByRole("textbox", { name: "Spoken turn text" }) as HTMLInputElement).value).toBe("Live draft");
});

it("does not submit Enter used to confirm IME text", async () => {
  const user = userEvent.setup();
  const { requests } = open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  const input = await screen.findByRole("textbox", { name: "Spoken turn text" });
  fireEvent.compositionStart(input);
  fireEvent.change(input, { target: { value: "नमस्ते" } });
  fireEvent.keyDown(input, { key: "Enter", isComposing: true, keyCode: 229 });
  expect(requests.some(r => r.path.endsWith("/turns"))).toBe(false);
  expect((input as HTMLInputElement).value).toBe("नमस्ते");
  fireEvent.compositionEnd(input);
  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(1));
});


it("keeps replacement text after a stop refusal and never starts another turn", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open({ manual: true });
  holdPlayback = true;
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "First{Enter}");
  await waitFor(() => expect(fake.lastTurn()).toBeTruthy());
  act(() => fake.emit(fake.lastTurn()!.id, "text_delta", { text: "Still writing. " }));
  await screen.findByText("Speaking…");
  fake.failNext(`POST /turns/${fake.lastTurn()!.id}/stop`, { status: 409, code: "conflict", message: "Stop not confirmed" });
  await user.type(screen.getByRole("textbox", { name: "Spoken turn text" }), "Keep replacement{Enter}");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull());
  expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(1);
  expect(screen.getByText(/Unsent live text is kept/)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Add live text to message draft" }));
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep replacement");
});

it("does not dispatch a pending replacement after End while terminal confirmation is outstanding", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open({ manual: true });
  holdPlayback = true;
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "First{Enter}");
  await waitFor(() => expect(fake.lastTurn()).toBeTruthy());
  const old = fake.lastTurn()!;
  act(() => fake.emit(old.id, "text_delta", { text: "Still writing. " }));
  await screen.findByText("Speaking…");
  const originalFetch = globalThis.fetch;
  let stopRequested = false;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith(`/turns/${old.id}/stop`)) { stopRequested = true; return new Response('{"ok":true}', { headers: { "Content-Type": "application/json" } }); }
    return originalFetch(input, init);
  });
  await user.type(screen.getByRole("textbox", { name: "Spoken turn text" }), "Later{Enter}");
  await waitFor(() => expect(stopRequested).toBe(true));
  await user.click(screen.getByRole("button", { name: "End live voice" }));
  act(() => fake.emit(old.id, "stopped", { message_id: "old-stopped", text: "Still writing." }));
  await new Promise(r => setTimeout(r, 30));
  expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(1);
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  expect((await screen.findByRole("textbox", { name: "Spoken turn text" }) as HTMLInputElement).value).toBe("Later");
});

it("retains live text after idle shutdown and can restore it without overwriting the ordinary draft", async () => {
  const user = userEvent.setup();
  open();
  await user.type(await screen.findByLabelText("Message"), "Ordinary");
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "Live");
  now = 36_000;
  await screen.findByText(/Live voice turned off after a quiet spell/);
  await user.click(screen.getByRole("button", { name: "Add live text to message draft" }));
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Ordinary\nLive");
});


it("recovers a per-thread live draft after remount without sending it", async () => {
  const user = userEvent.setup();
  open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "Survive remount");
  cleanup();
  const { requests } = open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  expect((await screen.findByRole("textbox", { name: "Spoken turn text" }) as HTMLInputElement).value).toBe("Survive remount");
  expect(requests.some(r => r.path.endsWith("/turns"))).toBe(false);
});

it("clears only the accepted live snapshot on explicit uncertain retry and retains the ordinary draft", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open({ manual: true });
  await user.type(await screen.findByLabelText("Message"), "Ordinary stays");
  const path = `POST /threads/${fake.threads[0].id}/turns`;
  fake.failNext(path, { network: true }); fake.failNext(path, { network: true });
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  await user.type(await screen.findByRole("textbox", { name: "Spoken turn text" }), "Uncertain live{Enter}");
  await screen.findByRole("button", { name: "Retry unconfirmed message" });
  await waitFor(() => expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull());
  const initial = requests.find(r => r.path.endsWith("/turns"))!.body as { request_id: string };
  expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(2);
  await user.click(screen.getByRole("button", { name: "Retry unconfirmed message" }));
  await waitFor(() => expect(requests.filter(r => r.path.endsWith("/turns"))).toHaveLength(3));
  // Acceptance clears the recovered draft; availability waits for a separate terminal event.
  await waitFor(() => expect(screen.queryByRole("button", { name: "Add live text to message draft" })).toBeNull());
  expect(screen.getByRole("button", { name: "Start live voice" }).hasAttribute("disabled")).toBe(true);
  act(() => fake.emit(fake.lastTurn()!.id, "completed", { text: "Retry accepted.", message_id: "accepted-live-retry" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Start live voice" }).hasAttribute("disabled")).toBe(false));
  const retry = requests.filter(r => r.path.endsWith("/turns")).at(-1)!.body;
  expect(retry).toMatchObject({ request_id: initial.request_id, spoken: true });
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Ordinary stays");
  expect(screen.queryByRole("button", { name: "Add live text to message draft" })).toBeNull();
});

it("removes a successfully retried microphone transcript while preserving the original ordinary draft", async () => {
  const user = userEvent.setup();
  const { requests, fake } = open();
  await user.type(await screen.findByLabelText("Message"), "Unrelated ordinary text");
  const path = `POST /threads/${fake.threads[0].id}/turns`;
  fake.failNext(path, { network: true }); fake.failNext(path, { network: true });
  await user.click(screen.getByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  say(600); quiet(1500);
  await screen.findByRole("button", { name: "Retry unconfirmed message" });
  await waitFor(() => expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull());
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Unrelated ordinary text What is a mutex");
  const original = requests.find(r => r.path.endsWith("/turns"))!.body as {request_id:string};
  await user.click(screen.getByRole("button", { name: "Retry unconfirmed message" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Retry unconfirmed message" })).toBeNull());
  expect(requests.filter(r => r.path.endsWith("/turns")).at(-1)!.body).toMatchObject({request_id:original.request_id,spoken:true});
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Unrelated ordinary text");
});

it("ends live voice before manually reading a reply", async () => {
  const user = userEvent.setup(); open();
  await user.click(await screen.findByRole("button", { name: "Start live voice" }));
  await screen.findByRole("region", { name: "Live voice" });
  const liveInput = await screen.findByRole("textbox", { name: "Spoken turn text" });
  await user.type(liveInput, "Explain a mutex{Enter}");
  await user.click(await screen.findByRole("button", { name: "Read aloud" }));
  await waitFor(() => expect(screen.queryByRole("region", { name: "Live voice" })).toBeNull());
});
