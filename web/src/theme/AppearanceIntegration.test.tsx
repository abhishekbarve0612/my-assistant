// @vitest-environment jsdom
import { act, cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../testing";
import { appearanceStore, THEMES } from "./appearance";
afterEach(() => { cleanup(); localStorage.clear(); appearanceStore.reset(); vi.unstubAllGlobals(); });
it("switches every theme without remounting the composer or sending its draft", async () => {
  const { fake } = renderApp("/", {}, (server) => {
    const { workspace, thread } = seedThread(server);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const composer = await screen.findByRole("textbox", { name: "Message" });
  await userEvent.type(composer, "A thought still in progress");
  for (const theme of THEMES) {
    act(() => appearanceStore.setTheme(theme.id));
    expect(screen.getByRole("textbox", { name: "Message" })).toBe(composer);
    expect(document.activeElement).toBe(composer);
    expect((composer as HTMLTextAreaElement).value).toBe("A thought still in progress");
  }
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});
it("opens Appearance from navigation and preserves the conversation draft on return", async () => {
  const { fake } = renderApp("/", {}, (server) => {
    const { workspace, thread } = seedThread(server);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  const composer = await screen.findByLabelText("Message");
  await userEvent.type(composer, "Keep this for later");
  const path = window.location.pathname;
  const shortcut = screen.getAllByRole("button", { name: "Appearance" })[0];
  await userEvent.click(shortcut);
  const picker = await screen.findByRole("dialog", { name: "Appearance" });
  expect(window.location.pathname).toBe(path);
  await userEvent.click(screen.getByRole("radio", { name: /Garden/ }));
  await userEvent.click(within(picker).getByRole("button", { name: "Close Appearance" }));
  expect(screen.getByLabelText("Message")).toBe(composer);
  expect((composer as HTMLTextAreaElement).value).toBe("Keep this for later");
  expect(document.activeElement).toBe(shortcut);
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});
it("keeps the large Appearance controls out of Settings and supports old bookmarks", async () => {
  renderApp("/settings");
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  expect(screen.queryByRole("radio", { name: /Garden/ })).toBeNull();
  act(() => { window.history.replaceState(null, "", "/settings#settings-appearance"); window.dispatchEvent(new PopStateEvent("popstate")); });
  expect(await screen.findByRole("dialog", { name: "Appearance" })).toBeTruthy();
});
