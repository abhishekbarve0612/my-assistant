// @vitest-environment jsdom
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";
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
  now = 0; played = []; holdPlayback = false; mic.onFrame = null; mic.stopped = 0; mic.refuse = false;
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

function open(options: { reachable?: boolean; interrupt?: boolean; interview?: boolean; replyDelayMs?: number } = {}) {
  const requests: { path: string; body: unknown }[] = [];
  let server!: FakeServer;
  renderApp(options.interview ? "/interview" : "/", { replyDelayMs: options.replyDelayMs ?? 5 }, (fake) => {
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
