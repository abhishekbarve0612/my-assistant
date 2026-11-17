// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("keeps limit controls available when the usage report is offline", async () => {
  renderApp("/settings#settings-spending", {}, (fake) => {
    fake.budgets = { session_limit_usd: "0.50", day_limit_usd: "2.00" };
    fake.failNext("GET /usage", { network: true });
  });
  // The first test in the file also pays for loading the Settings sections; give it room.
  expect((await screen.findByLabelText("Per day (USD)", {}, { timeout: 5000 }) as HTMLInputElement).value).toBe("2.00");
  await screen.findByRole("button", { name: "Retry spending" });
});

it("does not describe saved limits as failed when only the usage refresh fails", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-spending");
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
  const { fake } = renderApp("/settings#settings-spending");
  const session = await screen.findByLabelText("Per study session (USD)");
  await user.click(screen.getByRole("button", { name: "Save limits" }));
  await waitFor(() => expect(document.activeElement).toBe(session));
  expect(session.getAttribute("aria-invalid")).toBe("true");
  expect(fake.requests("PATCH", "/budgets")).toHaveLength(0);
});

it("recovers unsaved spending limits with their original request identity", async () => {
  const { fake } = renderApp("/settings#settings-spending");
  await userEvent.type(await screen.findByLabelText("Per study session (USD)"), "0.50");
  await userEvent.type(screen.getByLabelText("Per day (USD)"), "2.00");
  fake.failNext("PATCH /budgets", { message: "Limits refused.", status: 422 });
  await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
  await screen.findByText("Limits refused.");
  const first = fake.requests("PATCH", "/budgets")[0].body?.request_id;
  if (!screen.queryByRole("link", { name: "Me" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  await screen.findByRole("heading", { name: "Me", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  expect((await screen.findByLabelText("Per day (USD)") as HTMLInputElement).value).toBe("2.00");
  await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
  await screen.findByText("Limits saved.");
  expect(fake.requests("PATCH", "/budgets")[1].body?.request_id).toBe(first);
});

it("does not restore an old budget draft over limits changed elsewhere", async () => {
  const { fake } = renderApp("/settings#settings-spending", {}, (f) => { f.budgets = { session_limit_usd: "0.50", day_limit_usd: "2.00" }; });
  const day = await screen.findByLabelText("Per day (USD)"); await userEvent.clear(day); await userEvent.type(day, "3.00");
  if (!screen.queryByRole("link", { name: "Me" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  await screen.findByRole("heading", { name: "Me", level: 1 });
  fake.budgets = { session_limit_usd: "1.00", day_limit_usd: "5.00" };
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  expect((await screen.findByLabelText("Per day (USD)") as HTMLInputElement).value).toBe("5.00");
  expect(await screen.findByText(/Spending limits changed elsewhere/)).toBeTruthy();
});

it("requires a saved-state reload after an unconfirmed budget write", async () => {
  const { fake } = renderApp("/settings#settings-spending");
  await userEvent.type(await screen.findByLabelText("Per study session (USD)"), "0.50");
  const day = screen.getByLabelText("Per day (USD)"); await userEvent.type(day, "2.00");
  fake.failNext("PATCH /budgets", { network: true }); fake.failNext("PATCH /budgets", { network: true });
  await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
  expect(await screen.findByRole("button", { name: "Reload saved limits" })).toBeTruthy();
  expect(day.matches(":disabled")).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Reload saved limits" }));
  await waitFor(() => expect(day.matches(":disabled")).toBe(false));
  expect((day as HTMLInputElement).value).toBe("2.00");
});

it("does not claim a limit save when the read-back differs", async () => {
  const { fake } = renderApp("/settings#settings-spending");
  await userEvent.type(await screen.findByLabelText("Per study session (USD)"), "0.50");
  await userEvent.type(screen.getByLabelText("Per day (USD)"), "2.00");
  const base = fake.fetch;
  vi.stubGlobal("fetch", async (path: RequestInfo | URL, init?: RequestInit) => {
    const response = await base(path, init);
    if (init?.method === "PATCH" && String(path).endsWith("/budgets")) fake.budgets = { session_limit_usd: "1.00", day_limit_usd: "5.00" };
    return response;
  });
  await userEvent.click(screen.getByRole("button", { name: "Save limits" }));
  await userEvent.click(await screen.findByRole("button", { name: "Reload saved limits" }));
  await waitFor(() => expect((screen.getByLabelText("Per day (USD)") as HTMLInputElement).value).toBe("5.00"));
  expect(screen.queryByText("Limits saved.")).toBeNull();
});
