// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { ReplyPlayer } from "../replyPlayer";
const tick = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };
afterEach(() => vi.unstubAllGlobals());
function setup() {
  const elements: { onended: (() => void) | null; onerror: (() => void) | null; play: ReturnType<typeof vi.fn>; pause: ReturnType<typeof vi.fn>; playbackRate: number }[] = [];
  vi.stubGlobal("Audio", class {
    onended = null; onerror = null; playbackRate = 1;
    play = vi.fn().mockResolvedValue(undefined); pause = vi.fn();
    constructor() { elements.push(this); }
  });
  vi.stubGlobal("URL", class extends URL { static createObjectURL() { return "blob:audio"; } static revokeObjectURL = vi.fn(); });
  const synthesize = vi.fn(async (_text: string, _signal: AbortSignal) => new Blob(["audio"]));
  const state = vi.fn(); const error = vi.fn();
  const player = new ReplyPlayer({ speed: 1, language: "en", synthesize, state, error });
  return { player, elements, synthesize, state, error };
}
it("starts early, prepares one clip ahead and flushes the final words in order", async () => {
  const { player, elements, synthesize, state } = setup();
  player.update("First sentence. More", false); await tick();
  expect(elements).toHaveLength(1);
  player.update("First sentence. More text. Final words", false); await tick();
  elements[0].onended?.(); await tick();
  expect(synthesize.mock.calls.map(args => args[0])).toEqual(["First sentence.", "More text."]);
  player.update("First sentence. More text. Final words", true);
  elements[1].onended?.(); await tick(); elements[2].onended?.(); await tick();
  expect(state).toHaveBeenLastCalledWith(null);
  expect(synthesize.mock.calls.map(args => args[0])).toEqual(["First sentence.", "More text.", "Final words"]);
});
it("pause holds the queue, resume reuses the same audio, and speed changes don't synthesize", async () => {
  const { player, elements, synthesize, state } = setup();
  player.update("First sentence. Second sentence. Third sentence.", true); await tick();
  player.pause(); player.setSpeed(1.5);
  expect(elements[0].playbackRate).toBe(1.5);
  expect(state).toHaveBeenLastCalledWith("paused");
  const calls = synthesize.mock.calls.length;
  player.resume(); await tick();
  expect(elements[0].play).toHaveBeenCalledTimes(2);
  expect(synthesize).toHaveBeenCalledTimes(calls);
  player.stop();
});
it("does not play late audio after cancellation", async () => {
  const { player, elements, synthesize } = setup();
  let finish!: (blob: Blob) => void;
  synthesize.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  player.update("First sentence.", true); await tick(); player.stop(); finish(new Blob(["audio"])); await tick();
  expect(elements).toHaveLength(0);
});

it("prepares new streamed sentences while the current audio is still playing", async () => {
  const { player, elements, synthesize } = setup();
  player.update("First sentence. ", false); await tick();
  player.update("First sentence. Second sentence. Third sentence. ", false); await tick();
  expect(elements).toHaveLength(1);
  expect(synthesize.mock.calls.map(args => args[0])).toEqual(["First sentence.", "Second sentence."]);
  player.stop();
});
it("keeps a completed reply's clip boundaries identical to its streaming boundaries", async () => {
  const streamed = setup();
  streamed.player.update("First sentence. ", false); await tick();
  streamed.player.update("First sentence. Second sentence.", true); await tick();
  streamed.elements[0].onended?.(); await tick();
  const first = streamed.synthesize.mock.calls.map(args => args[0]); streamed.player.stop();
  const replay = setup(); replay.player.update("First sentence. Second sentence.", true); await tick();
  expect(replay.synthesize.mock.calls.map(args => args[0])).toEqual(first); replay.player.stop();
});
it("does not finish or start the next clip while paused during synthesis", async () => {
  const { player, elements, synthesize } = setup();
  let finish!: (blob: Blob) => void;
  synthesize.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  player.update("First sentence. Second sentence.", true); await tick();
  player.pause(); finish(new Blob(["audio"])); await tick();
  expect(elements).toHaveLength(0); expect(synthesize).toHaveBeenCalledTimes(1);
  player.resume(); await tick(); expect(elements).toHaveLength(1); player.stop();
});

it("resumes into waiting when paused between streamed sentences", async () => {
  const { player, elements, state } = setup();
  player.update("First sentence. ", false); await tick(); elements[0].onended?.(); await tick();
  player.pause(); player.resume(); await tick();
  expect(state).toHaveBeenLastCalledWith("waiting"); player.stop();
});

it("leaves an actionable error when audio fails and cancels queued playback", async () => {
  const { player, elements, error, state } = setup();
  player.update("First sentence. Second sentence.", true);
  // Stop at the async synthesis boundary, before the element is created.
  await Promise.resolve(); await Promise.resolve();
  await tick();
  elements[0].onerror?.(); await tick();
  expect(player.stopped).toBe(true); expect(error).toHaveBeenCalledTimes(1);
  expect(state).toHaveBeenLastCalledWith(null); expect(elements).toHaveLength(1);
});
it("stops obsolete audio when already queued reply text is revised", async () => {
  const { player, elements, error } = setup();
  player.update("First sentence. ", false); await tick();
  player.update("An entirely different answer.", true); await tick();
  expect(player.stopped).toBe(true); expect(elements[0].pause).toHaveBeenCalled();
  expect(error).toHaveBeenCalledTimes(1);
});

it("plays streamed code explanations in sequence without synthesizing metadata or code", async () => {
  const { player, elements, synthesize, error } = setup();
  player.update("Before.\n", false); await tick();
  player.update('Before.\n<!-- assistant-code-speech: {"summary":"This example', false); await tick();
  expect(synthesize.mock.calls.map(args => args[0])).toEqual(["Before."]);
  player.update('Before.\n<!-- assistant-code-speech: {"summary":"This example constructs the service from its dependencies."} -->\n```java\nreturn new AdminService(depA, depB);\n```\nAfter.', true);
  await tick();
  for (let index = 0; index < 5; index++) { elements[index]?.onended?.(); await tick(); }
  expect(synthesize.mock.calls.map(args => args[0]).join(" ").replace(/\s+/g, " ")).toBe("Before. This example constructs the service from its dependencies. After.");
  expect(error).not.toHaveBeenCalled();
  player.stop();
});
