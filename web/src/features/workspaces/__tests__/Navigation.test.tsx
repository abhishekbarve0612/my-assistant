// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("opens Notes from Learning with its own creation flow", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/today");
  fake.addWorkspace("Learning");
  if (!screen.queryByRole("link", { name: "Notes" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("link", { name: "Notes" }));
  await screen.findByRole("heading", { name: "Make notes from material", level: 1 });
  expect(window.location.pathname).toBe("/notes");
  expect(screen.getByLabelText("What would you like to understand?")).toBeTruthy();
});

it("moves keyboard focus to the new screen and updates the tab title", async () => {
  const user = userEvent.setup();
  renderApp("/workspaces");
  await screen.findByRole("heading", { name: "Study", level: 1 });
  await user.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  expect(document.title).toBe("Settings · Assistant");
});

it("shows the five rooms first and keeps every other page under More", async () => {
  const user = userEvent.setup();
  renderApp("/learn");
  const nav = await screen.findByRole("navigation", { name: "Primary" });
  const rooms = [["Today", "/today"], ["Study", "/workspaces"], ["Write", "/write"], ["Notebook", "/notebooks"], ["Practice", "/learn"]];
  for (const [name, path] of rooms) expect(within(nav).getByRole("link", { name }).getAttribute("href")).toBe(path);
  expect(within(nav).getByRole("link", { name: "Practice" }).getAttribute("aria-current")).toBe("page");
  const more = within(nav).getByRole("button", { name: /More/ });
  expect(more.getAttribute("aria-expanded")).toBe("false");
  await user.click(more);
  expect(more.getAttribute("aria-expanded")).toBe("true");
  for (const [name, path] of [["Talk", "/chat"], ["Inbox", "/inbox"], ["Library", "/library"], ["Interview", "/interview"], ["DSA practice", "/dsa"], ["Project practice", "/projects"], ["Me", "/me"]]) {
    expect(within(nav).getByRole("link", { name }).getAttribute("href")).toBe(path);
  }
});

it("keeps More closed on a secondary page until explicitly opened", async () => {
  renderApp("/chat");
  const nav = await screen.findByRole("navigation", { name: "Primary" });
  expect(within(nav).getByRole("button", { name: /More/ }).getAttribute("aria-expanded")).toBe("false");
  await userEvent.click(within(nav).getByRole("button", { name: "More" }));
  const talk = within(nav).getByRole("link", { name: "Talk" });
  expect(talk.getAttribute("href")).toBe("/chat");
  expect(talk.getAttribute("aria-current")).toBe("page");
});

it("keeps a sub-page's room lit, such as Study inside a workspace", async () => {
  const { fake } = renderApp("/today");
  const workspace = fake.addWorkspace("Spring Boot");
  window.history.pushState(null, "", `/workspaces/${workspace.id}`); window.dispatchEvent(new PopStateEvent("popstate"));
  const nav = await screen.findByRole("navigation", { name: "Primary" });
  await waitFor(() => expect(within(nav).getByRole("link", { name: "Study" }).getAttribute("aria-current")).toBe("page"));
});
