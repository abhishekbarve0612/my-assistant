// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
const time = () => screen.findByLabelText("Quiet from");

it("retries failed reminder and routine reads independently", async () => {
  renderApp("/me", {}, (fake) => {
    fake.failNext("GET /reminders/settings", { message: "Reminder settings offline." });
    fake.failNext("GET /routine-items", { message: "Routine settings offline." });
  });
  await userEvent.click(await screen.findByRole("button", { name: "Retry reminders" }));
  expect(await time()).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Retry routine nudges" }));
  expect(await screen.findByRole("checkbox", { name: /Eye break/ })).toBeTruthy();
  expect(screen.queryByText("Reminder settings offline.")).toBeNull();
  expect(screen.queryByText("Routine settings offline.")).toBeNull();
});

it("recovers reminder choices after navigation without saving them", async () => {
  const { fake } = renderApp("/me");
  await userEvent.clear(await time()); await userEvent.type(await time(), "21:30");
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  if (!screen.queryByRole("link", { name: "Me" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  expect((await time() as HTMLInputElement).value).toBe("21:30");
  expect(fake.learning.reminderSettings.quiet_start).toBe("22:00");
  expect(fake.requests("PATCH", "/reminders/settings")).toHaveLength(0);
});

it("does not restore a reminder draft over changed server preferences", async () => {
  const { fake } = renderApp("/me");
  await userEvent.clear(await time()); await userEvent.type(await time(), "21:30");
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  fake.learning.reminderSettings.quiet_start = "23:00";
  if (!screen.queryByRole("link", { name: "Me" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  expect((await time() as HTMLInputElement).value).toBe("23:00");
  expect(await screen.findByText(/Reminder settings changed elsewhere/)).toBeTruthy();
});

it("validates required times inline and focuses the first invalid field", async () => {
  const { fake } = renderApp("/me");
  const field = await time(); await userEvent.clear(field);
  await userEvent.click(screen.getByRole("button", { name: "Save reminders" }));
  expect(await screen.findByText("Choose a time for quiet hours to start.")).toBeTruthy();
  expect(field.getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(field);
  expect(fake.requests("PATCH", "/reminders/settings")).toHaveLength(0);
});

it("locks reminder inputs during saves and preserves refused choices", async () => {
  const { fake } = renderApp("/me");
  const field = await time(); await userEvent.clear(field); await userEvent.type(field, "21:30");
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "PATCH" && String(path).endsWith("/reminders/settings") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Save reminders" }));
  expect(field.matches(":disabled")).toBe(true);
  finish!(Response.json({ code: "invalid", message: "Schedule refused." }, { status: 422 }));
  expect(await screen.findByText("Schedule refused.")).toBeTruthy();
  expect((field as HTMLInputElement).value).toBe("21:30");
  expect(field.matches(":disabled")).toBe(false);
});

it("does not allow overlapping changes to the same routine nudge", async () => {
  const { fake } = renderApp("/me");
  const field = await screen.findByRole("checkbox", { name: /Eye break/ });
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "PATCH" && String(path).includes("/routine-items/") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(field);
  expect((field as HTMLInputElement).disabled).toBe(true);
  await userEvent.click(field);
  finish!(Response.json({ code: "invalid", message: "Nudge refused." }, { status: 422 }));
  expect(await screen.findByText("Nudge refused.")).toBeTruthy();
  expect((field as HTMLInputElement).checked).toBe(false);
});

it("reports blocked notification permission separately from a saved schedule", async () => {
  vi.stubGlobal("Notification", { permission: "default", requestPermission: vi.fn().mockResolvedValue("denied") });
  renderApp("/me");
  const region = await screen.findByRole("region", { name: "Reminders" });
  await userEvent.click(await within(region).findByRole("checkbox", { name: /Show reminders as browser notifications/ }));
  await userEvent.click(within(region).getByRole("button", { name: "Save reminders" }));
  expect(await within(region).findByText("Reminders saved. Notifications are blocked in this browser.")).toBeTruthy();
});

it("reconciles an unconfirmed reminder save from the server without sending again", async () => {
  const { fake } = renderApp("/me");
  await userEvent.clear(await time()); await userEvent.type(await time(), "21:30");
  fake.failNext("PATCH /reminders/settings", { network: true }); fake.failNext("PATCH /reminders/settings", { network: true });
  await userEvent.click(screen.getByRole("button", { name: "Save reminders" }));
  const reload = await screen.findByRole("button", { name: "Reload saved reminders" });
  fake.learning.reminderSettings.quiet_start = "21:30";
  await userEvent.click(reload);
  expect(await screen.findByText("Reminders saved.")).toBeTruthy();
  expect((await time() as HTMLInputElement).value).toBe("21:30");
  expect(fake.requests("PATCH", "/reminders/settings")).toHaveLength(2);
});
