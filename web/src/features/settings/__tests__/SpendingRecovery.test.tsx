// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("keeps limit controls available when the usage report is offline", async () => {
  renderApp("/settings", {}, (fake) => {
    fake.budgets = { session_limit_usd: "0.50", day_limit_usd: "2.00" };
    fake.failNext("GET /usage", { network: true });
  });
  expect((await screen.findByLabelText("Per day (USD)" ) as HTMLInputElement).value).toBe("2.00");
  await screen.findByRole("button", { name: "Retry spending" });
});

it("does not describe saved limits as failed when only the usage refresh fails", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings");
  await user.type(await screen.findByLabelText("Per study session (USD)"), "0.50");
  await user.type(screen.getByLabelText("Per day (USD)"), "2.00");
  fake.failNext("GET /usage", { network: true });
  await user.click(screen.getByRole("button", { name: "Save limits" }));
  await screen.findByText("Limits saved.");
  expect(fake.budgets).toEqual({ session_limit_usd: "0.50", day_limit_usd: "2.00" });
  await screen.findByRole("button", { name: "Retry spending" });
  expect(screen.queryByText(/Nothing changed/)).toBeNull();
});

it("focuses the first invalid spending field", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings");
  const session = await screen.findByLabelText("Per study session (USD)");
  await user.click(screen.getByRole("button", { name: "Save limits" }));
  await waitFor(() => expect(document.activeElement).toBe(session));
  expect(session.getAttribute("aria-invalid")).toBe("true");
  expect(fake.requests("PATCH", "/budgets")).toHaveLength(0);
});
