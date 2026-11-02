// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("keeps the latest reply visible when the message pane shrinks, without moving an earlier reading position", async () => {
  const callbacks: (() => void)[] = [];
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { callbacks.push(callback); }
    observe() {} disconnect() {}
  });
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "assistant", "A saved reply", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await screen.findByText("A saved reply");
  const log = screen.getByRole("log");
  Object.defineProperties(log, { scrollHeight: { value: 2000 }, clientHeight: { value: 300 }, scrollTop: { value: 1500, writable: true } });
  act(() => callbacks.forEach(callback => callback()));
  expect(log.scrollTop).toBe(2000);
  log.scrollTop = 100; fireEvent.scroll(log);
  act(() => callbacks.forEach(callback => callback()));
  expect(log.scrollTop).toBe(100);
});

it("lets the owner read earlier text while a reply streams, then jump back", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, (fake) => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.type(await screen.findByLabelText("Message"), "Explain");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  const log = screen.getByRole("log", { name: "Conversation" });
  Object.defineProperties(log, { scrollHeight: { value: 2000 }, clientHeight: { value: 500 }, scrollTop: { value: 100, writable: true } });
  fireEvent.scroll(log);
  const main = screen.getByRole("main");
  main.scrollTop = 37;
  act(() => fake.emit(fake.lastTurn()!.id, "text_delta", { text: "A new part of the reply" }));
  await screen.findByText("A new part of the reply");
  expect(log.scrollTop).toBe(100);
  await user.click(screen.getByRole("button", { name: "Jump to latest" }));
  expect(log.scrollTop).toBe(2000);
  expect(main.scrollTop).toBe(37);
});

it("copies a completed reply and announces success", async () => {
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "assistant", "A useful answer", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.click(await screen.findByRole("button", { name: "Copy reply" }));
  expect(write).toHaveBeenCalledWith("A useful answer");
  await screen.findByText("Reply copied.");
});

it("offers manual copying when clipboard access fails", async () => {
  const user = userEvent.setup();
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("Denied"));
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "assistant", "Keep this readable", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.click(await screen.findByRole("button", { name: "Copy reply" }));
  await screen.findByText(/Select the reply text and copy it/);
  expect(screen.getByText("Keep this readable")).toBeTruthy();
});

it("does not send the Enter used to finish text composition", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, (fake) => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const box = await screen.findByLabelText("Message");
  await user.type(box, "日本語");
  // WebKit can end composition before keydown and expose only keyCode 229.
  fireEvent.keyDown(box, { key: "Enter", keyCode: 229, isComposing: false });
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
  expect((box as HTMLTextAreaElement).value).toBe("日本語");
  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.requests("POST", "/threads/")).toHaveLength(1));
});

it("describes the length problem on the message field and keeps oversized text editable", async () => {
  const { fake } = renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const box = await screen.findByLabelText("Message") as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "a".repeat(8001) } });
  const description = box.getAttribute("aria-describedby");
  expect(description).toBeTruthy();
  expect(document.getElementById(description!)?.textContent).toMatch(/8,000 characters/);
  expect(box.getAttribute("aria-invalid")).toBe("true");
  expect((screen.getByRole("button", { name: "Send" }) as HTMLButtonElement).disabled).toBe(true);
  expect(box.value).toHaveLength(8001);
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});
