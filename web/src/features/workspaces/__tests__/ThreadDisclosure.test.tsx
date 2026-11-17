// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("keeps an unfinished new thread while the creation panel is closed", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "assistant", "Your existing conversation.", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  const toggle = await screen.findByRole("button", { name: "New conversation" });
  expect(screen.queryByLabelText("Conversation name")).toBeNull();
  expect(await screen.findByText("Your existing conversation.")).toBeTruthy();
  await user.click(toggle);
  await user.type(screen.getByRole("textbox", { name: "Conversation name" }), "Questions for later");
  await user.selectOptions(screen.getByLabelText("Start as"), "coach");
  await user.click(screen.getByText("Set up this session"));
  await user.type(screen.getByLabelText("Session aim (optional)"), "Plan my revision");
  await user.click(screen.getByRole("button", { name: "Close New conversation" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(screen.getByRole("button", { name: "New conversation" }));
  expect((screen.getByRole("textbox", { name: "Conversation name" }) as HTMLInputElement).value).toBe("Questions for later");
  expect((screen.getByLabelText("Start as") as HTMLSelectElement).value).toBe("coach");
  expect((screen.getByLabelText("Session aim (optional)") as HTMLInputElement).value).toBe("Plan my revision");
});

it("starts immediately without optional setup or sending a message", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "New conversation" }));
  const panel = within(screen.getByRole("dialog", { name: "New conversation" }));
  await user.type(panel.getByLabelText("Conversation name"), "Quick question");
  await user.click(panel.getByRole("button", { name: "Start chat" }));
  await screen.findByRole("heading", { name: "Quick question", level: 2 });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(fake.requests("POST", "/workspaces/")).toHaveLength(1);
  expect(fake.requests("PUT", "/threads/")).toHaveLength(0);
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});

it("retries an optional aim after creation without making another thread", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  let failed = false;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (!failed && String(input).endsWith("/intention") && init?.method === "PUT") {
      failed = true;
      return new Response(JSON.stringify({ error: { code: "invalid", message: "Aim not accepted." } }), { status: 422, headers: { "Content-Type": "application/json" } });
    }
    return fake.fetch(input, init);
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "New conversation" }));
  await user.type(screen.getByLabelText("Conversation name"), "Interview revision");
  await user.click(screen.getByText("Set up this session"));
  await user.type(screen.getByLabelText("Session aim (optional)"), "Review Spring Boot");
  await user.click(screen.getByRole("button", { name: "Start chat" }));
  await screen.findByText(/Your conversation is ready, but we couldn't confirm its aim/);
  expect(fake.requests("POST", "/workspaces/")).toHaveLength(1);
  await user.click(screen.getByRole("button", { name: "Close New conversation" }));
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(screen.getByRole("button", { name: "New conversation" }));
  expect((screen.getByLabelText("Session aim (optional)") as HTMLInputElement).value).toBe("Review Spring Boot");
  expect((screen.getByLabelText("Conversation name") as HTMLInputElement).disabled).toBe(true);
  await user.click(screen.getByRole("button", { name: "Save aim and open chat" }));
  await screen.findByRole("heading", { name: "Interview revision", level: 2 });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(fake.requests("POST", "/workspaces/")).toHaveLength(1);
  expect(fake.requests("PUT", "/threads/")[0].body?.text).toBe("Review Spring Boot");
});

it("opens an already-created thread without retrying its failed optional aim", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith("/intention") && init?.method === "PUT") throw new Error("Connection lost");
    return fake.fetch(input, init);
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "New conversation" }));
  await user.type(screen.getByLabelText("Conversation name"), "Start anyway");
  await user.click(screen.getByText("Set up this session"));
  await user.type(screen.getByLabelText("Session aim (optional)"), "Optional direction");
  await user.click(screen.getByRole("button", { name: "Start chat" }));
  await screen.findByText(/Your conversation is ready, but we couldn't confirm its aim/);
  await user.click(screen.getByRole("button", { name: "Open conversation" }));
  await screen.findByRole("heading", { name: "Start anyway", level: 2 });
  expect(fake.requests("POST", "/workspaces/")).toHaveLength(1);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("accepts only one creation submit while the request is pending", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let calls = 0;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith("/threads") && init?.method === "POST") { calls++; await gate; }
    return fake.fetch(input, init);
  });
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(await screen.findByRole("button", { name: "New conversation" }));
  const name = screen.getByLabelText("Conversation name");
  await user.type(name, "Only one thread");
  try {
    act(() => { fireEvent.submit(name.closest("form")!); fireEvent.submit(name.closest("form")!); });
    expect(calls).toBe(1);
    expect((screen.getByRole("button", { name: "Close New conversation" }) as HTMLButtonElement).disabled).toBe(true);
  } finally { release(); }
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(fake.requests("POST", "/workspaces/")).toHaveLength(1);
});
