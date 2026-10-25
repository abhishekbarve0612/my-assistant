// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
function setup() {
  return renderApp("/today", {}, (fake) => {
    const workspace = fake.addWorkspace("Algorithms"); const problem = fake.dsa.addProblem();
    fake.dsa.revisits.push({ id: "revisit-one", problem_id: problem.id, workspace_id: workspace.id, label: problem.label, difficulty: "Easy", due_on: "2026-10-24", interval_days: 3, text: "Try this again from scratch." });
  });
}

it("opens the due problem with its owning workspace selected", async () => {
  const { fake } = setup();
  await userEvent.click(await screen.findByRole("link", { name: "Practise again" }));
  await screen.findByRole("button", { name: "Start practice" });
  expect((screen.getByLabelText("Learning workspace") as HTMLSelectElement).value).toBe(fake.workspaces[0].id);
  expect(screen.getByRole("heading", { name: "485. Max Consecutive Ones" })).toBeTruthy();
});

it("reconciles a lost dismissal response before offering another action", async () => {
  const { fake } = setup();
  await screen.findByRole("link", { name: "Practise again" });
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/revisit-one/dismiss")) throw new TypeError("lost response");
    return response;
  });
  await userEvent.click(screen.getByRole("button", { name: "Dismiss re-solve" }));
  await waitFor(() => expect(screen.queryByRole("link", { name: "Practise again" })).toBeNull());
  expect(fake.requests("POST", "/dsa/revisits/revisit-one/dismiss")).toHaveLength(1);
});

it("keeps Today usable when this server has no DSA routes", async () => {
  const { fake } = renderApp("/today", {}, (f) => { f.failNext("GET /dsa/revisits", { missing: true }); });
  await screen.findByRole("heading", { name: "Today", level: 1 });
  await waitFor(() => expect(fake.requests("GET", "/dsa/revisits")).toHaveLength(1));
  expect(screen.queryByText(/That isn't part of this version/)).toBeNull();
  expect(screen.getByRole("link", { name: "Start a workspace" })).toBeTruthy();
});

it("checks re-solves again when the configured day changes without an initial duplicate", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-10-25T02:00:00Z"));
  const { act } = await import("@testing-library/react");
  const { fake } = renderApp("/today");
  await waitFor(() => expect(fake.requests("GET", "/dsa/revisits")).toHaveLength(1));
  act(() => window.dispatchEvent(new CustomEvent("assistant:settings-changed", { detail: { ...fake.settings, timezone: "America/Los_Angeles" } })));
  await waitFor(() => expect(fake.requests("GET", "/dsa/revisits")).toHaveLength(2));
});
