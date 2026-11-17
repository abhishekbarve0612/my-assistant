// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";
import { TOKEN_KEY } from "../../capture/bookmarklet";

beforeEach(() => localStorage.clear());
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("masks the extension key until it is deliberately revealed", async () => {
  renderApp("/settings#settings-capture-from-the-browser");
  await userEvent.click(await screen.findByRole("button", { name: "Set up the Chrome extension" }));
  const key = await screen.findByLabelText("Extension capture key");
  expect((key as HTMLInputElement).type).toBe("password");
  await userEvent.click(screen.getByRole("button", { name: "Show capture key" }));
  expect((key as HTMLInputElement).type).toBe("text");
  await userEvent.click(screen.getByRole("button", { name: "Hide capture key" }));
  expect((key as HTMLInputElement).type).toBe("password");
});

it("forgets this browser's key after revocation and offers setup again", async () => {
  const { fake } = renderApp("/settings#settings-capture-from-the-browser");
  await userEvent.click(await screen.findByRole("button", { name: "Set up this device" }));
  await waitFor(() => expect(localStorage.getItem(TOKEN_KEY)).toBe(fake.captureDevices[0].token));
  await userEvent.click(screen.getByRole("button", { name: "Revoke" }));
  expect(await screen.findByRole("button", { name: "Set up this device" })).toBeTruthy();
  expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
});

it("clears a failed device read after a successful retry", async () => {
  const { fake } = renderApp("/settings#settings-capture-from-the-browser", {}, (f) => f.failNext("GET /capture/devices", { message: "Capture list unavailable." }));
  expect(await screen.findByText("Capture list unavailable.")).toBeTruthy();
  const section = screen.getByRole("heading", { name: "Capture from the browser" }).closest("section")!;
  const retry = Array.from(section.querySelectorAll("button")).find((button) => button.textContent === "Retry")!;
  await userEvent.click(retry);
  await waitFor(() => expect(fake.requests("GET", "/capture/devices")).toHaveLength(2));
  expect(screen.queryByText("Capture list unavailable.")).toBeNull();
});
