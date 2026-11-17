// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists each connection with how to fix it, and runs a free test", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-connection-health");
  const section = await screen.findByRole("region", { name: "Connection health" });
  expect(await within(section).findByText("Nothing needs attention.")).toBeTruthy();
  expect(within(section).getByText("Demo mode: replies are placeholders.")).toBeTruthy();
  expect(within(section).getByText(/ASSISTANT_TELEGRAM_BOT_TOKEN/)).toBeTruthy();
  expect(within(section).queryByRole("button", { name: "Test Telegram" })).toBeNull();

  fake.connections.testResult = { ok: false, error: "The speech server isn't answering." };
  await user.click(within(section).getByRole("button", { name: "Test Voice (speech server)" }));
  expect(await within(section).findByText("Voice (speech server): The speech server isn't answering.")).toBeTruthy();
  expect(within(section).getByText("1 connection needs attention.")).toBeTruthy();
  expect(within(section).getByText("Needs attention")).toBeTruthy();

  fake.connections.testResult = { ok: true, error: null };
  await user.click(within(section).getByRole("button", { name: "Test Voice (speech server)" }));
  expect(await within(section).findByText("Voice (speech server) works.")).toBeTruthy();
  expect(within(section).getByText("Nothing needs attention.")).toBeTruthy();
});
