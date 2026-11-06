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
  await user.click(await screen.findByRole("link", { name: "Notes" }));
  await screen.findByRole("heading", { name: "Notes", level: 1 });
  expect(window.location.pathname).toBe("/notes");
  expect(screen.getByLabelText("What would you like to understand?")).toBeTruthy();
});

it("moves keyboard focus to the new screen and updates the tab title", async () => {
  const user = userEvent.setup();
  renderApp("/workspaces");
  await screen.findByRole("heading", { name: "Workspaces", level: 1 });
  await user.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  expect(document.title).toBe("Settings · Assistant");
});

it("groups the existing destinations while retaining their routes and active state", async () => {
  renderApp("/learn");
  const nav = await screen.findByRole("navigation", { name: "Primary" });
  const daily = within(nav).getByRole("group", { name: "Your day" });
  const learning = within(nav).getByRole("group", { name: "Learning" });
  const practice = within(nav).getByRole("group", { name: "Practice" });
  expect(within(daily).getByRole("link", { name: "Today" }).getAttribute("href")).toBe("/today");
  expect(within(daily).getByRole("link", { name: "Me" }).getAttribute("href")).toBe("/me");
  expect(within(learning).getByRole("link", { name: "Library" }).getAttribute("href")).toBe("/library");
  expect(within(learning).getByRole("link", { name: "Learning activities" }).getAttribute("aria-current")).toBe("page");
  for (const [name, path] of [["Interview", "/interview"], ["DSA practice", "/dsa"], ["Project practice", "/projects"]]) {
    expect(within(practice).getByRole("link", { name }).getAttribute("href")).toBe(path);
  }
});


it("retains Talk in Your day with its current-page state", async () => {
  renderApp("/chat");
  const nav = await screen.findByRole("navigation", { name: "Primary" });
  const group = within(nav).getByRole("group", { name: "Your day" });
  const talk = within(group).getByRole("link", { name: "Talk" });
  expect(talk.getAttribute("href")).toBe("/chat");
  expect(talk.getAttribute("aria-current")).toBe("page");
});
