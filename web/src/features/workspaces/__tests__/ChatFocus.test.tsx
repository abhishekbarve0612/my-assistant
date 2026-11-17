// @vitest-environment jsdom
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";
import { navigate } from "../../../router";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("reports reading Focus to the native shell and resets on exit, navigation and unmount", async () => {
  const user = userEvent.setup();
  const postMessage = vi.fn();
  let conversationPath = "";
  Object.defineProperty(window, "webkit", { configurable: true, value: { messageHandlers: { readingFocus: { postMessage } } } });
  try {
    renderApp("/", {}, fake => {
      const { workspace, thread } = seedThread(fake);
      conversationPath = `/workspaces/${workspace.id}/threads/${thread.id}`;
      return conversationPath;
    });
    await screen.findByLabelText("Message");
    expect(postMessage).toHaveBeenLastCalledWith({ focused: false });
    await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
    await user.click(screen.getByRole("button", { name: "Focus" }));
    expect(postMessage).toHaveBeenLastCalledWith({ focused: true });
    act(() => window.dispatchEvent(new Event("assistant:exit-reading-focus")));
    expect(postMessage).toHaveBeenLastCalledWith({ focused: false });
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeTruthy();
    await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
    await user.click(screen.getByRole("button", { name: "Focus" }));
    act(() => navigate("/today"));
    await screen.findByRole("navigation", { name: "Primary" });
    expect(postMessage).toHaveBeenLastCalledWith({ focused: false });
    act(() => navigate(conversationPath));
    await screen.findByLabelText("Message");
    await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
    await user.click(screen.getByRole("button", { name: "Focus" }));
    expect(postMessage).toHaveBeenLastCalledWith({ focused: true });
    cleanup();
    expect(postMessage).toHaveBeenLastCalledWith({ focused: false });
  } finally { delete (window as Window & { webkit?: unknown }).webkit; }
});

it("preserves the live conversation, draft, and sidebar choice across Focus view", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const box = await screen.findByLabelText("Message");
  await user.type(box, "Explain");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  await user.type(box, "My next question");
  const log = screen.getByRole("log");
  await user.click(screen.getByRole("button", { name: "Hide conversations" }));
  expect(screen.queryByRole("complementary", { name: "Conversations" })).toBeNull();
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(screen.getByRole("button", { name: "Focus" }));
  expect(screen.queryByRole("navigation", { name: "Primary" })).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Subject views" })).toBeNull();
  act(() => fake.emit(fake.lastTurn()!.id, "text_delta", { text: "Still streaming" }));
  await screen.findByText("Still streaming");
  expect(screen.getByRole("log")).toBe(log);
  expect(screen.getByLabelText("Message")).toBe(box);
  expect((box as HTMLTextAreaElement).value).toBe("My next question");
  await user.click(screen.getByRole("button", { name: "Reading options" }));
  await user.click(screen.getByRole("button", { name: "Exit Focus" }));
  expect(screen.getByRole("navigation", { name: "Primary" })).toBeTruthy();
  expect(screen.queryByRole("complementary", { name: "Conversations" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Show conversations" }));
  expect(screen.getByRole("complementary", { name: "Conversations" })).toBeTruthy();
  expect(fake.requests("GET", `/turns/${fake.lastTurn()!.id}/events`)).toHaveLength(1);
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(screen.getByRole("button", { name: "Focus" }));
  act(() => navigate("/today"));
  expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
  expect(document.querySelector(".app.is-chat-focused")).toBeNull();
});

it("removes setup from Focus and remembers reading width without replacing the composer", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const box = await screen.findByLabelText("Message");
  await user.type(box, "Keep this draft");
  await user.click(screen.getByRole("button", { name: "Conversation options" }));
  await user.selectOptions(screen.getByRole("combobox", { name: "Conversation width" }), "full");
  await user.click(screen.getByRole("button", { name: "Focus" }));
  expect(screen.queryByRole("button", { name: "Conversation settings" })).toBeNull();
  expect(screen.queryByRole("button", { name: "New conversation" })).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Reply as" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Raft leader election" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Reading options" }));
  expect((screen.getByRole("combobox", { name: "Conversation width" }) as HTMLSelectElement).value).toBe("full");
  await user.selectOptions(screen.getByRole("combobox", { name: "Conversation width" }), "reading");
  await user.click(screen.getByRole("button", { name: "Close Reading options" }));
  expect(screen.getByLabelText("Message")).toBe(box);
  expect((box as HTMLTextAreaElement).value).toBe("Keep this draft");
  expect(document.querySelector(".conversation")?.getAttribute("data-width")).toBe("reading");
  cleanup();
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await screen.findByLabelText("Message");
  await user.click(screen.getByRole("button", { name: "Conversation options" }));
  expect((screen.getByRole("combobox", { name: "Conversation width" }) as HTMLSelectElement).value).toBe("reading");
});

it("collapses navigation while keeping destinations accessible", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await screen.findByLabelText("Message");
  await user.click(screen.getByRole("button", { name: "Collapse navigation" }));
  expect(document.querySelector(".app.is-nav-collapsed")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Today" })).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Expand navigation" }));
  expect(document.querySelector(".app.is-nav-collapsed")).toBeNull();
});

it("opens settings on demand and keeps settings drafts and the composer mounted", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const box = await screen.findByLabelText("Message");
  await user.type(box, "A thought in progress");
  expect(screen.queryByRole("region", { name: "Session focus" })).toBeNull();
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(screen.getByRole("button", { name: "Conversation settings" }));
  const aim = await screen.findByLabelText("What do you want from this session?");
  await user.type(aim, "Prepare for an interview");
  await user.click(screen.getByText("How I explain things"));
  expect(screen.getByText(/Subject defaults/)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Close Conversation settings" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await user.click(screen.getByRole("button", { name: "Conversation settings" }));
  expect(screen.getByLabelText("What do you want from this session?")).toBe(aim);
  expect((aim as HTMLInputElement).value).toBe("Prepare for an interview");
  expect(screen.getByLabelText("Message")).toBe(box);
  expect((box as HTMLTextAreaElement).value).toBe("A thought in progress");
});

it('reports Write Focus to the native shell and keeps the scratchpad mounted', async()=>{
 const postMessage=vi.fn();Object.defineProperty(window,'webkit',{configurable:true,value:{messageHandlers:{readingFocus:{postMessage}}}});
 try{renderApp('/write');const box=await screen.findByLabelText('Your letter');const user=userEvent.setup();await user.type(box,'Words to keep');await user.click(screen.getByRole('button',{name:'Focus'}));expect(postMessage).toHaveBeenLastCalledWith({focused:true});expect(screen.getByLabelText('Your letter')).toBe(box);expect(screen.queryByRole('navigation',{name:'Primary'})).toBeNull();await user.click(screen.getByRole('button',{name:'Exit Focus'}));expect(postMessage).toHaveBeenLastCalledWith({focused:false});expect((box as HTMLTextAreaElement).value).toBe('Words to keep');}finally{delete(window as Window&{webkit?:unknown}).webkit;}
});
