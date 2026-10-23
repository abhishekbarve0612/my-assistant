// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("moves keyboard focus to the new screen and updates the tab title", async () => {
  const user = userEvent.setup();
  renderApp("/workspaces");
  await screen.findByRole("heading", { name: "Workspaces", level: 1 });
  await user.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  expect(document.title).toBe("Settings · Assistant");
});
