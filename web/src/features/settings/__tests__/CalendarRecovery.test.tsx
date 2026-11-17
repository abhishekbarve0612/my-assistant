// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("lets the owner check the connection after completing calendar setup in another tab", async () => {
  const user = userEvent.setup();
  vi.spyOn(window, "open").mockReturnValue(null);
  const { fake } = renderApp("/settings#settings-google-calendar");
  await user.click(await screen.findByRole("button", { name: "Connect Google Calendar" }));
  const check = await screen.findByRole("button", { name: "Check connection" });
  fake.calendar = { connected: true, calendar_name: "Assistant" };
  await user.click(check);
  expect(await screen.findByRole("button", { name: "Disconnect" })).toBeTruthy();
});
