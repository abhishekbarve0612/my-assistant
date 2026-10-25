// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer } from "../../../api/fake";
import { ownerDate, useOwnerTime } from "../useLocalDate";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

it("uses the owner's date when the same instant falls on different calendar days", () => {
  const at = new Date("2026-10-24T20:00:00Z");
  expect(ownerDate(at, "Asia/Kolkata")).toBe("2026-10-25");
  expect(ownerDate(at, "America/Los_Angeles")).toBe("2026-10-24");
});

function Clock() {
  const time = useOwnerTime();
  return <p>{time.error ?? time.today ?? "Waiting for owner timezone"}</p>;
}

it("changes the date at owner midnight and after a saved timezone change", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.setSystemTime(new Date("2026-10-24T18:29:50Z"));
  const fake = new FakeServer(); vi.stubGlobal("fetch", fake.fetch);
  render(<Clock />);
  await screen.findByText("2026-10-24");
  act(() => { vi.advanceTimersByTime(60_000); });
  await screen.findByText("2026-10-25");
  act(() => window.dispatchEvent(new CustomEvent("assistant:settings-changed", { detail: { ...fake.settings, timezone: "America/Los_Angeles" } })));
  await screen.findByText("2026-10-24");
});

it("does not invent a browser-local date when owner settings cannot be loaded", async () => {
  const fake = new FakeServer(); fake.failNext("GET /settings", { network: true });
  vi.stubGlobal("fetch", fake.fetch); render(<Clock />);
  await waitFor(() => expect(screen.getByText(/couldn't load your timezone/i)).toBeTruthy());
  expect(screen.queryByText(/^2026-/)).toBeNull();
});

it("does not let a delayed settings read reverse a newer confirmed timezone change", async () => {
  vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-10-24T20:00:00Z"));
  const fake = new FakeServer(); let release!: (response: Response) => void;
  vi.stubGlobal("fetch", () => new Promise<Response>((resolve) => { release = resolve; }));
  render(<Clock />);
  act(() => window.dispatchEvent(new CustomEvent("assistant:settings-changed", { detail: { ...fake.settings, timezone: "America/Los_Angeles" } })));
  await screen.findByText("2026-10-24");
  await act(async () => { release(Response.json(fake.settings)); });
  expect(screen.getByText("2026-10-24")).toBeTruthy();
});
