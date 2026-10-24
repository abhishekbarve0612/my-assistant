// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSpeechInput } from "../useSpeechInput";

type ResultEvent = { resultIndex: number; results: Array<Array<{ transcript: string }> & { isFinal: boolean }> };
class Speech {
  static instances: Speech[] = [];
  static failStart = false;
  lang = "";
  continuous = false;
  interimResults = false;
  onstart: (() => void) | null = null;
  onend: (() => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onresult: ((event: ResultEvent) => void) | null = null;
  start = vi.fn(() => { if (Speech.failStart) throw new Error("Unavailable"); });
  stop = vi.fn();
  abort = vi.fn();
  constructor() { Speech.instances.push(this); }
}

beforeEach(() => { Speech.instances = []; Speech.failStart = false; vi.stubGlobal("SpeechRecognition", Speech); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("reports starting separately, and does not start two microphone sessions", () => {
  const hook = renderHook(() => useSpeechInput(vi.fn()));
  act(() => { hook.result.current.toggle(); hook.result.current.toggle(); });
  expect(Speech.instances).toHaveLength(1);
  expect(Speech.instances[0].stop).toHaveBeenCalledTimes(1);
});

it("reports microphone permission failures with an actionable explanation", () => {
  const hook = renderHook(() => useSpeechInput(vi.fn()));
  act(() => { hook.result.current.toggle(); });
  expect(hook.result.current.status).toBe("starting");
  act(() => { Speech.instances[0].onerror?.({ error: "not-allowed" }); });
  expect(hook.result.current.listening).toBe(false);
  expect(hook.result.current.error).toMatch(/microphone permission/i);
});

it("adds only final speech and releases the microphone on unmount", () => {
  const onText = vi.fn();
  const hook = renderHook(() => useSpeechInput(onText));
  act(() => { hook.result.current.toggle(); Speech.instances[0].onstart?.(); });
  expect(hook.result.current.listening).toBe(true);
  const result = Object.assign([{ transcript: "  A spoken draft  " }], { isFinal: true });
  act(() => { Speech.instances[0].onresult?.({ resultIndex: 0, results: [result] }); });
  expect(onText).toHaveBeenCalledWith("A spoken draft");
  const lateResult = Speech.instances[0].onresult;
  hook.unmount();
  lateResult?.({ resultIndex: 0, results: [result] });
  expect(onText).toHaveBeenCalledTimes(1);
  expect(Speech.instances[0].abort).toHaveBeenCalledTimes(1);
});

it("keeps a start failure in the UI instead of throwing from a click handler", () => {
  Speech.failStart = true;
  const hook = renderHook(() => useSpeechInput(vi.fn()));
  act(() => { hook.result.current.toggle(); });
  expect(hook.result.current.status).toBe("idle");
  expect(hook.result.current.error).toMatch(/could not start/i);
});

it("ignores trailing speech after explicit cancellation", () => {
  const onText = vi.fn();
  const hook = renderHook(() => useSpeechInput(onText));
  act(() => { hook.result.current.toggle(); });
  const lateResult = Speech.instances[0].onresult;
  act(() => hook.result.current.cancel());
  lateResult?.({ resultIndex: 0, results: [Object.assign([{ transcript: "Late" }], { isFinal: true })] });
  expect(onText).not.toHaveBeenCalled();
  expect(hook.result.current.status).toBe("idle");
});

it("releases browser dictation when the page becomes hidden and ignores late speech", () => {
  const onText = vi.fn();
  const hook = renderHook(() => useSpeechInput(onText));
  act(() => hook.result.current.toggle());
  const lateResult = Speech.instances[0].onresult;
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  try {
    act(() => document.dispatchEvent(new Event("visibilitychange")));
    expect(Speech.instances[0].abort).toHaveBeenCalledOnce();
    act(() => lateResult?.({ resultIndex: 0, results: [Object.assign([{ transcript: "Background speech" }], { isFinal: true })] }));
    expect(onText).not.toHaveBeenCalled();
    expect(hook.result.current.status).toBe("idle");
  } finally { visibility.mockRestore(); }
});
