// @vitest-environment jsdom
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function browserSpeech() {
  const utterances: { text: string; onend: (() => void) | null; onerror: (() => void) | null; rate: number; lang: string }[] = [];
  vi.stubGlobal("SpeechSynthesisUtterance", class {
    onend = null; onerror = null; rate = 1; lang = "";
    constructor(public text: string) { utterances.push(this); }
  });
  const speak = vi.fn(); const cancel = vi.fn();
  vi.stubGlobal("speechSynthesis", { speak, cancel });
  return { utterances, speak, cancel };
}
it("reads a reply only when asked and keeps code and URLs out of speech", async () => {
  const browser = browserSpeech(); const user = userEvent.setup();
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings = { ...fake.voice.settings, enabled: true, auto_read: true, voice: null, speed: 1.25, language: "hi" };
    fake.addMessage(thread.id, "assistant", "# A mutex\n\nA **lock**. [Reference](https://example.test).\n\n```java\nsecretCode();\n```", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const read = await screen.findByRole("button", { name: "Read aloud" });
  expect(browser.speak).not.toHaveBeenCalled();
  await user.click(read);
  await waitFor(() => expect(browser.utterances).toHaveLength(1));
  expect(browser.utterances[0].text).toContain("A lock.");
  expect(browser.utterances[0].text).not.toContain("Code shown on screen.");
  expect(browser.utterances[0].text).not.toMatch(/secretCode|https:|```|\*\*/);
  expect(browser.utterances[0]).toMatchObject({ rate: 1.25, lang: "hi-IN" });
  await user.click(screen.getByRole("button", { name: "Stop read-aloud" }));
  expect(browser.cancel).toHaveBeenCalledTimes(1);
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});
it("auto-reads a newly completed reply once, then stops when chat is hidden", async () => {
  const browser = browserSpeech(); const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings.enabled = true; fake.voice.settings.auto_read = true;
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.type(await screen.findByLabelText("Message"), "Explain a mutex");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  const turn = fake.lastTurn()!;
  act(() => fake.emit(turn.id, "text_delta", { text: "A partial reply" }));
  expect(browser.speak).not.toHaveBeenCalled();
  act(() => fake.emit(turn.id, "completed", { message_id: "m-spoken", text: "The completed reply.", cost: { status: "demo", microusd: 0 } }));
  await waitFor(() => expect(browser.speak).toHaveBeenCalledTimes(1));
  await user.click(screen.getByRole("link", { name: "Material" }));
  expect(browser.cancel).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole("link", { name: "Conversation" }));
  expect(browser.speak).toHaveBeenCalledTimes(1);
});
it("falls back to browser speech when a local server becomes unavailable", async () => {
  const browser = browserSpeech(); const user = userEvent.setup();
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings.enabled = true;
    fake.voice.server = { configured: true, reachable: true, fallback: null, voices: [] };
    fake.addMessage(thread.id, "assistant", "A reply to read.", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => String(input).endsWith("/voice/speak")
    ? Response.json({ code: "voice_unavailable", message: "Local speech stopped.", details: { fallback: "browser" } }, { status: 503 }) : fake.fetch(input, init));
  await user.click(await screen.findByRole("button", { name: "Read aloud" }));
  await waitFor(() => expect(browser.speak).toHaveBeenCalledTimes(1));
  await screen.findByText(/Using browser read-aloud/);
});

it("plays native speech audio and releases it on Stop", async () => {
  const user = userEvent.setup();
  const audio: { pause: ReturnType<typeof vi.fn>; play: ReturnType<typeof vi.fn> }[] = [];
  vi.stubGlobal("Audio", class {
    onended = null; onerror = null;
    pause = vi.fn(); play = vi.fn().mockResolvedValue(undefined);
    constructor(public src: string) { audio.push(this); }
  });
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL { static createObjectURL() { return "blob:reply-audio"; } static revokeObjectURL = revoke; });
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings.enabled = true;
    fake.voice.server = { configured: true, reachable: true, fallback: null, voices: [] };
    fake.addMessage(thread.id, "assistant", "Read this locally.", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.click(await screen.findByRole("button", { name: "Read aloud" }));
  await waitFor(() => expect(audio[0]?.play).toHaveBeenCalledTimes(1));
  await user.click(screen.getByRole("button", { name: "Stop read-aloud" }));
  expect(audio[0].pause).toHaveBeenCalled();
  await waitFor(() => expect(revoke).toHaveBeenCalledWith("blob:reply-audio"));
  expect(fake.requests("POST", "/voice/speak")).toHaveLength(1);
});

it("reads a long reply in bounded parts and finishes without replaying text", async () => {
  const browser = browserSpeech(); const user = userEvent.setup();
  const original = "One complete sentence. ".repeat(410).trim();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings.enabled = true;
    fake.addMessage(thread.id, "assistant", original, "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.click(await screen.findByRole("button", { name: "Read aloud" }));
  for (let part = 0; part < 3; part++) {
    await waitFor(() => expect(browser.utterances).toHaveLength(part + 1));
    expect(Array.from(browser.utterances[part].text).length).toBeLessThanOrEqual(4000);
    act(() => browser.utterances[part].onend?.());
  }
  await screen.findByRole("button", { name: "Read aloud" });
  expect(browser.utterances.map((part) => part.text).join(" ")).toBe(original);
});
