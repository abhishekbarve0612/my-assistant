// @vitest-environment jsdom
import { act, cleanup, screen } from "@testing-library/react";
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
  await userEvent.type(await screen.findByLabelText("Message"), "Keep this for later");
  // Both desktop and phone shortcuts lead to the same stable settings anchor.
  await userEvent.click(screen.getAllByRole("link", { name: "Appearance" })[0]);
  const heading = await screen.findByRole("heading", { name: "Appearance", level: 2 });
  expect(document.activeElement).toBe(heading);
  await userEvent.click(screen.getByRole("radio", { name: /Garden/ }));
  await userEvent.click(screen.getByRole("link", { name: "Distributed systems" }));
  expect((await screen.findByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep this for later");
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});
