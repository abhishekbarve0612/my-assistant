// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("opens a problem without revealing its pattern and starts one canonical practice thread", async () => {
  const { fake } = renderApp("/dsa", {}, (f) => { f.addWorkspace("Algorithms"); });
  await userEvent.type(await screen.findByLabelText("Problem number, name or link"), "485");
  await userEvent.click(screen.getByRole("button", { name: "Open problem" }));
  await screen.findByRole("heading", { name: "485. Max Consecutive Ones" });
  expect(screen.queryByText("Array")).toBeNull();
  expect(screen.queryByText("Track a running count.")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Start practice" }));
  await waitFor(() => expect(window.location.pathname).toMatch(/\/workspaces\/.*\/threads\//));
  await screen.findByRole("textbox", { name: "Solution code" });
  expect(screen.getByRole("textbox", { name: "Message" })).toBeTruthy();
  expect(fake.dsa.sessions).toHaveLength(1);
  expect(fake.requests("POST", "/dsa/sessions")[0].body?.language).toBe("java");
});

it("opens an assistant-proposed problem in the editor and keeps a link back to chat", async () => {
  const prompt = "Given an integer array, return the sum of all positive elements.";
  renderApp("/", {}, fake => {
    const workspace = fake.addWorkspace("Algorithms");
    const thread = fake.addThread(workspace.id, "Practice ideas", "study");
    fake.addMessage(thread.id, "assistant", prompt, "study");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Practice this problem" }));
  const statement = await screen.findByRole("textbox", { name: "Problem statement" }) as HTMLTextAreaElement;
  await waitFor(() => expect(statement.value).toBe(prompt));
  await userEvent.click(screen.getByRole("button", { name: "Save statement" }));
  await userEvent.click(await screen.findByRole("button", { name: "Start practice" }));
  await screen.findByRole("textbox", { name: "Solution code" });
  expect(screen.getByRole("link", { name: "Back to chat" })).toBeTruthy();
});

it("recovers from a fetch refusal with a pasted statement", async () => {
  renderApp("/dsa", {}, (f) => { f.addWorkspace("Algorithms"); });
  await userEvent.type(await screen.findByLabelText("Problem number, name or link"), "12345");
  await userEvent.click(screen.getByRole("button", { name: "Open problem" }));
  await userEvent.click(await screen.findByRole("button", { name: "Paste statement" }));
  await userEvent.type(screen.getByLabelText("Problem statement"), "Given an array of integers, return its largest value.");
  await userEvent.click(screen.getByRole("button", { name: "Save statement" }));
  expect((await screen.findAllByText("Pasted")).length).toBeGreaterThan(0);
  expect((screen.getByRole("button", { name: "Start practice" }) as HTMLButtonElement).disabled).toBe(false);
});

it("retries an unconfirmed start using exactly the original request identity", async () => {
  const { fake } = renderApp("/dsa", {}, (f) => { f.addWorkspace("Algorithms"); });
  await userEvent.type(await screen.findByLabelText("Problem number, name or link"), "485");
  await userEvent.click(screen.getByRole("button", { name: "Open problem" }));
  await screen.findByRole("button", { name: "Start practice" });
  let lost = false;
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (!lost && String(url).endsWith("/dsa/sessions") && init?.method === "POST") { lost = true; throw new TypeError("lost response"); }
    return response;
  });
  await userEvent.click(screen.getByRole("button", { name: "Start practice" }));
  await screen.findByRole("button", { name: "Retry original start" });
  expect(fake.dsa.sessions).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Retry original start" }));
  await waitFor(() => expect(window.location.pathname).toMatch(/\/threads\//));
  const calls = fake.requests("POST", "/dsa/sessions");
  expect(calls).toHaveLength(2);
  expect(calls[1].body).toEqual(calls[0].body);
  expect(fake.dsa.sessions).toHaveLength(1);
});

it("keeps setup editable after a definitive start refusal", async () => {
  const { fake } = renderApp("/dsa", {}, (f) => { f.addWorkspace("Algorithms"); });
  await userEvent.type(await screen.findByLabelText("Problem number, name or link"), "485");
  await userEvent.click(screen.getByRole("button", { name: "Open problem" }));
  await screen.findByRole("button", { name: "Start practice" });
  fake.failNext("POST /dsa/sessions", { status: 422, code: "invalid", message: "Choose another workspace." });
  await userEvent.click(screen.getByRole("button", { name: "Start practice" }));
  await screen.findByText("Choose another workspace.");
  expect((screen.getByLabelText("Learning workspace") as HTMLSelectElement).disabled).toBe(false);
  expect(screen.queryByRole("button", { name: "Retry original start" })).toBeNull();
  expect(fake.dsa.sessions).toHaveLength(0);
});
