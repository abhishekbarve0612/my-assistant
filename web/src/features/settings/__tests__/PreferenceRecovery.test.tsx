// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
it("reloads saved delivery preferences before another change after an unconfirmed write", async () => {
  const { fake } = renderApp("/settings#settings-how-the-assistant-talks-to-you");
  const deep = await screen.findByRole("radio", { name: /^Deep/ });
  fake.failNext("PATCH /settings", { network: true }); fake.failNext("PATCH /settings", { network: true });
  await userEvent.click(deep);
  const reload = await screen.findByRole("button", { name: "Reload saved preferences" });
  expect(deep.matches(":disabled")).toBe(true);
  fake.settings.detail = "deep";
  await userEvent.click(reload);
  await waitFor(() => expect((deep as HTMLInputElement).checked).toBe(true));
  expect(deep.matches(":disabled")).toBe(false);
});
