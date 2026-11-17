// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("connects Settings to the documented model endpoints with server-confirmed saves", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-models");
  await user.selectOptions(await screen.findByRole("combobox", { name: "Primary chat model" }), "demo-deep");
  await user.click(screen.getByRole("button", { name: "Save model" }));
  await screen.findByText("Model saved: Deep work (example).");
  expect(fake.modelSettings.primary).toBe("demo-deep");
  expect(fake.log.filter((entry) => entry.method === "PUT" && entry.path === "/settings/model")).toEqual([
    { method: "PUT", path: "/settings/model", body: { primary: "demo-deep" } },
  ]);
  await user.selectOptions(screen.getByRole("combobox", { name: "Primary chat model" }), "");
  await user.click(screen.getByRole("button", { name: "Save model" }));
  await waitFor(() => expect(fake.modelSettings.primary).toBeNull());
});

it("keeps delivery preferences usable when model routes are missing", async () => {
  renderApp("/settings#settings-models", {}, (fake) => { fake.failNext("GET /models", { missing: true }); });
  await screen.findByText(/Model selection is not available on this server/);
  expect(await screen.findByRole("radio", { name: /Socratic/ })).toBeTruthy();
});
