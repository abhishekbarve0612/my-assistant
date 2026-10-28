// @vitest-environment jsdom
import { act, cleanup, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { FakeServer, sampleAction } from "../../../api/fake";
import { renderApp } from "../../../testing";
import { useTodaySuggestions } from "../useTodaySuggestions";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

for (const decision of ["accepted", "dropped"] as const) {
  it(`does not restore actionable suggestions after a refresh overlaps ${decision}`, async () => {
    const fake = new FakeServer();
    const workspace = fake.addWorkspace("Systems");
    const workspaces = [workspace];
    const action = sampleAction({ id: "a1", workspace_id: workspace.id, state: "suggested", title: "Explain an election" });
    fake.actions.push(action);
    let finishWrite!: () => void;
    const writeGate = new Promise<void>(resolve => { finishWrite = resolve; });
    let holdRead = false;
    let finishRead: () => void = () => {};
    vi.stubGlobal("fetch", async (...args: Parameters<typeof fake.fetch>) => {
      const url = String(args[0]);
      if (url.endsWith("/actions/a1/transitions")) await writeGate;
      const response = await fake.fetch(...args);
      if (holdRead && url.includes("state=suggested")) {
        return new Promise<Response>(resolve => { finishRead = () => resolve(response); });
      }
      return response;
    });
    const hook = renderHook(({ refreshKey }) => useTodaySuggestions(workspaces, refreshKey, () => {}), { initialProps: { refreshKey: "initial" } });
    await waitFor(() => expect(hook.result.current.items?.[0]?.state).toBe("suggested"));
    holdRead = true;
    let write!: Promise<void>;
    act(() => { write = hook.result.current.decide(action, decision); });
    await act(async () => { hook.rerender({ refreshKey: "refresh-during-write" }); });
    await act(async () => { finishWrite(); await write; });
    expect(hook.result.current.items?.find(item => item.id === "a1")?.state).toBe(decision);
    await act(async () => { holdRead = false; finishRead(); });
    await waitFor(() => expect(hook.result.current.items?.find(item => item.id === "a1")?.state).toBe(decision));
    expect(hook.result.current.items?.filter(item => item.state === "suggested")).toHaveLength(0);
  });
}

it("does not let a delayed background plan refresh replace a confirmed minutes save", async () => {
  const { fake } = renderApp("/today", {}, fake => { fake.addWorkspace("Systems"); });
  const day = await screen.findByRole("region", { name: "Systems" });
  await within(day).findByRole("button", { name: "Change" });
  const fetch = fake.fetch;
  let hold = true;
  let refreshCaptured!: () => void;
  const captured = new Promise<void>(resolve => { refreshCaptured = resolve; });
  let finishRefresh!: () => void;
  vi.stubGlobal("fetch", async (...args: Parameters<typeof fetch>) => {
    const body = JSON.parse(String(args[1]?.body ?? "{}"));
    const response = await fetch(...args);
    if (hold && String(args[0]).endsWith("/workspaces/w1/daily-plans") && !("available_minutes" in body)) {
      hold = false;
      refreshCaptured();
      return new Promise<Response>(resolve => { finishRefresh = () => resolve(response); });
    }
    return response;
  });
  await userEvent.click(within(day).getByRole("button", { name: "Change" }));
  await userEvent.clear(within(day).getByLabelText("Minutes today"));
  await userEvent.type(within(day).getByLabelText("Minutes today"), "45");
  const visibility = vi.spyOn(document, "visibilityState", "get");
  const now = vi.spyOn(Date, "now");
  await act(async () => {
    visibility.mockReturnValue("hidden"); now.mockReturnValue(1_000_000); document.dispatchEvent(new Event("visibilitychange"));
    visibility.mockReturnValue("visible"); now.mockReturnValue(1_060_000); document.dispatchEvent(new Event("visibilitychange"));
  });
  await captured;
  await userEvent.click(within(day).getByRole("button", { name: "Plan my day" }));
  await within(day).findByText(/45 minutes today/);
  await act(async () => { finishRefresh(); });
  await waitFor(() => expect(within(day).getByText(/45 minutes today/)).toBeTruthy());
  expect(within(day).queryByText(/30 minutes today/)).toBeNull();
});

it("keeps stale suggestion actions unavailable throughout a pending retry", async () => {
  const fake = new FakeServer();
  const workspace = fake.addWorkspace("Systems");
  const workspaces = [workspace];
  const action = sampleAction({ id: "a1", workspace_id: workspace.id, state: "suggested", title: "Explain an election" });
  fake.actions.push(action);
  let fail = false;
  let hold = false;
  let finishRead: () => void = () => {};
  vi.stubGlobal("fetch", async (...args: Parameters<typeof fake.fetch>) => {
    if (String(args[0]).includes("state=suggested") && fail) return new Response("{}", { status: 503 });
    const response = await fake.fetch(...args);
    if (String(args[0]).includes("state=suggested") && hold) return new Promise<Response>(resolve => { finishRead = () => resolve(response); });
    return response;
  });
  const hook = renderHook(() => useTodaySuggestions(workspaces, "initial", () => {}));
  await waitFor(() => expect(hook.result.current.items?.length).toBe(1));
  fail = true;
  await act(async () => { await hook.result.current.reload(); });
  expect(hook.result.current.readError).toBeTruthy();
  fail = false; hold = true;
  let read!: Promise<void>;
  act(() => { read = hook.result.current.reload(); });
  await act(async () => { await hook.result.current.decide(action, "accepted"); });
  expect(fake.actions.find(item => item.id === "a1")?.state).toBe("suggested");
  await act(async () => { hold = false; finishRead(); await read; });
  expect(hook.result.current.readError).toBeNull();
});
