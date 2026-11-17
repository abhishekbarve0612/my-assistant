// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("collapses settings in one action without losing unfinished input, and opens a linked group", async () => {
  const { fake } = renderApp("/settings#settings-reply-name"); const user = userEvent.setup();
  const input = await screen.findByRole("textbox", { name: "Name used in replies" });
  await user.type(input, "Unfinished name");
  await user.click(screen.getByRole("button", { name: "Collapse all settings groups" }));
  expect((input.closest("details") as HTMLDetailsElement).open).toBe(false);
  await user.click(screen.getByRole("link", { name: "Your name" }));
  await waitFor(() => expect((input.closest("details") as HTMLDetailsElement).open).toBe(true));
  expect(screen.getByRole("textbox", { name: "Name used in replies" })).toBe(input);
  expect((input as HTMLInputElement).value).toBe("Unfinished name");
  await user.click(screen.getByRole("button", { name: "Expand all settings groups" }));
  expect(await screen.findByRole("heading", { name: "Phone setup" })).toBeTruthy();
  expect(fake.requests("PATCH", "/settings")).toHaveLength(0);
});
