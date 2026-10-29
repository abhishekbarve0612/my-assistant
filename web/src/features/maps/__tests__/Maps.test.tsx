// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("proposes a starter map, accepts it and opens Learn mode on a topic", async () => {
  const { fake } = renderApp("/learn", {}, (f) => { f.addWorkspace("System design"); });
  const map = await screen.findByRole("region", { name: "Learning map" });
  await userEvent.click(await within(map).findByRole("button", { name: "Propose High-level design" }));
  await userEvent.click(await within(map).findByRole("button", { name: "Use this map" }));
  expect(await within(map).findByText(/Next up:/)).toBeTruthy();
  await userEvent.click(within(map).getByRole("button", { name: /Indexes/ }));
  await userEvent.click(await within(map).findByRole("button", { name: "Learn this" }));
  await waitFor(() => expect(window.location.pathname).toMatch(/\/workspaces\/.+\/threads\/.+/));
  const bar = await screen.findByRole("status", { name: "Learn mode" });
  expect(within(bar).getByText("Warm-up").getAttribute("aria-current")).toBe("step");
  expect(fake.maps.learn).toHaveLength(1);
  await userEvent.click(within(bar).getByRole("button", { name: "Switch to Answer mode" }));
  await waitFor(() => expect(screen.queryByRole("status", { name: "Learn mode" })).toBeNull());
  expect(fake.maps.learn[0].state).toBe("ended");
});

it("plans today's session, walks it in order and closes it", async () => {
  const { fake } = renderApp("/today", {}, (f) => { const w = f.addWorkspace("System design"); f.maps.addMap(w.id); });
  const card = await screen.findByRole("region", { name: "Today's session" });
  expect(within(card).getByText("Warm up: 2 recall questions")).toBeTruthy();
  expect(within(card).getByText(/Lab: B\+tree index depth/)).toBeTruthy();
  await userEvent.click(within(card).getByRole("button", { name: "45 min" }));
  await userEvent.click(within(card).getByRole("button", { name: "Start the session" }));
  expect(await within(card).findByText("Weakest first, mixed across topics.")).toBeTruthy();
  for (let part = 0; part < 3; part++) await userEvent.click(await within(card).findByRole("button", { name: "Done, next part" }));
  await userEvent.type(within(card).getByLabelText(/One line on how it went/), "Indexes clicked.");
  await userEvent.click(within(card).getByRole("button", { name: "Close the session" }));
  expect(await within(card).findByText(/Closed for today: “Indexes clicked.”/)).toBeTruthy();
  expect(fake.maps.sessions[0].state).toBe("closed");
});

it("hides today's session when there is nothing to do but close", async () => {
  renderApp("/today", {}, (f) => { f.addWorkspace("Empty"); });
  await screen.findByRole("heading", { name: "Today" });
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByRole("region", { name: "Today's session" })).toBeNull();
});
