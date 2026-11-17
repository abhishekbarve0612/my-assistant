// @vitest-environment jsdom
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("cancels dictation when switching to Material while keeping the conversation draft", async () => {
  let recognition: { onresult: ((event: unknown) => void) | null; abort: ReturnType<typeof vi.fn> };
  vi.stubGlobal("SpeechRecognition", class {
    onresult = null;
    start() {}
    stop() {}
    abort = vi.fn();
    constructor() { recognition = this; }
  });
  const user = userEvent.setup();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.type(await screen.findByLabelText("Message"), "Keep this draft");
  const transcript = screen.getByRole("log", { name: "Conversation" });
  await user.click(screen.getByRole("button", { name: "Dictate" }));
  const trailing = recognition!.onresult;
  await user.click(screen.getByRole("link", { name: "Material" }));
  expect(transcript.isConnected).toBe(true);
  expect(recognition!.abort).toHaveBeenCalledTimes(1);
  act(() => trailing?.({ resultIndex: 0, results: [Object.assign([{ transcript: "Hidden speech" }], { isFinal: true })] }));
  await user.click(screen.getByRole("link", { name: "Conversation" }));
  expect((await screen.findByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep this draft");
  expect(screen.getByRole("button", { name: "Dictate" }).getAttribute("aria-pressed")).toBe("false");
});

it("returns to the selected thread after a tab switch and keeps its reply connection", async () => {
  const user = userEvent.setup();
  let original = "";
  const { fake } = renderApp("/", { replies: "manual" }, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.addThread(workspace.id, "A newer thread");
    original = `/workspaces/${workspace.id}/threads/${thread.id}`;
    return original;
  });
  await user.type(await screen.findByLabelText("Message"), "Keep answering this thread");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  const turn = fake.lastTurn()!;
  await user.click(screen.getByRole("link", { name: "Material" }));
  expect(screen.getByRole("link", { name: "Conversation" }).getAttribute("href")).toBe(original);
  expect(turn.listeners.size).toBe(1);
  act(() => fake.emit(turn.id, "text_delta", { text: "A reply that kept going" }));
  await user.click(screen.getAllByRole("link", { name: "Practice" }).find(link => link.getAttribute("href") !== "/learn")!);
  expect(screen.getByRole("link", { name: "Conversation" }).getAttribute("href")).toBe(original);
  await user.click(screen.getByRole("link", { name: "Conversation" }));
  expect(window.location.pathname).toBe(original);
  await screen.findByText("A reply that kept going");
  expect(fake.requests("GET", `/turns/${turn.id}/events`)).toHaveLength(1);
});
