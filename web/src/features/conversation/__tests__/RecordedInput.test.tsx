// @vitest-environment jsdom
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function recording() {
  const trackStop = vi.fn();
  const stream = { getTracks: () => [{ stop: trackStop }] };
  const getUserMedia = vi.fn().mockResolvedValue(stream);
  vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { mediaDevices: { getUserMedia } }));
  const instances: Recorder[] = [];
  class Recorder {
    static isTypeSupported() { return true; }
    mimeType = "audio/webm"; state = "inactive";
    ondataavailable: ((event: { data: Blob }) => void) | null = null;
    onstop: (() => void) | null = null;
    onerror: (() => void) | null = null;
    constructor() { instances.push(this); }
    start() { this.state = "recording"; }
    stop() { this.state = "inactive"; this.ondataavailable?.({ data: new Blob(["recorded speech"], { type: this.mimeType }) }); this.onstop?.(); }
  }
  vi.stubGlobal("MediaRecorder", Recorder);
  return { trackStop, getUserMedia, instances, stream };
}
function openVoiceThread() {
  return renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.voice.settings.enabled = true;
    fake.voice.server = { configured: true, reachable: true, voices: [], fallback: null };
    fake.voice.transcript = "A locally transcribed question";
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
}
it("records only on request and appends the transcript without sending the message", async () => {
  const mic = recording(); const user = userEvent.setup();
  const { fake } = openVoiceThread();
  const record = await screen.findByRole("button", { name: "Record a voice draft" });
  expect(mic.getUserMedia).not.toHaveBeenCalled();
  await user.type(screen.getByLabelText("Message"), "Keep my writing.");
  await user.click(record);
  await user.click(await screen.findByRole("button", { name: "Finish recording" }));
  await waitFor(() => expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep my writing. A locally transcribed question"));
  expect(mic.trackStop).toHaveBeenCalled();
  expect(fake.requests("POST", "/voice/transcribe")).toHaveLength(1);
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});
it("cancels recording on a tab switch without uploading late audio", async () => {
  const mic = recording(); const user = userEvent.setup();
  const { fake } = openVoiceThread();
  await user.click(await screen.findByRole("button", { name: "Record a voice draft" }));
  await screen.findByRole("button", { name: "Finish recording" });
  const trailing = mic.instances[0].onstop;
  await user.click(screen.getByRole("link", { name: "Material" }));
  act(() => trailing?.());
  expect(mic.trackStop).toHaveBeenCalled();
  expect(fake.requests("POST", "/voice/transcribe")).toHaveLength(0);
});
it("handles denied microphone access while preserving typed text", async () => {
  const mic = recording(); const user = userEvent.setup();
  mic.getUserMedia.mockRejectedValue(new DOMException("Denied", "NotAllowedError"));
  openVoiceThread();
  await user.type(await screen.findByLabelText("Message"), "Keep this draft");
  await user.click(await screen.findByRole("button", { name: "Record a voice draft" }));
  await screen.findByText(/Recording needs microphone permission/);
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep this draft");
});
it("closes a microphone that resolves after the conversation was hidden", async () => {
  const mic = recording(); const user = userEvent.setup();
  let resolve!: (stream: typeof mic.stream) => void;
  mic.getUserMedia.mockReturnValue(new Promise((done) => { resolve = done; }));
  const { fake } = openVoiceThread();
  await user.click(await screen.findByRole("button", { name: "Record a voice draft" }));
  await user.click(screen.getByRole("link", { name: "Material" }));
  await act(async () => { resolve(mic.stream); });
  expect(mic.trackStop).toHaveBeenCalled();
  expect(mic.instances).toHaveLength(0);
  expect(fake.requests("POST", "/voice/transcribe")).toHaveLength(0);
});
