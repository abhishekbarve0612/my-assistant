// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ActivityPanel } from "./ActivityPanel";
import type { Activity } from "../../api/learningActivities";

afterEach(() => { cleanup(); window.localStorage.clear(); vi.unstubAllGlobals(); });
const run = (extra = {}): Activity => ({ id: "run", workspace_id: "w", kind: "order", prompt: "Order these steps", state: "ready", revision: 1, items: [{ id: "b", text: "Second" }, { id: "a", text: "First" }], hints: [], hints_remaining: 1, feedback: null, attempt_id: null, ...extra });

it("offers keyboard-operable ordering and keeps one request after an uncertain send", async () => {
  const user = userEvent.setup(); const requests: Record<string, unknown>[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url, init) => { requests.push(JSON.parse(init.body)); throw Error("offline"); }));
  render(<ActivityPanel run={run()} onChange={vi.fn()} />);
  await user.click(screen.getByRole("button", { name: "Move First up" }));
  await user.click(screen.getByRole("button", { name: "Save answer" }));
  await screen.findByRole("button", { name: "Retry unconfirmed action" });
  await user.click(screen.getByRole("button", { name: "Retry unconfirmed action" }));
  await waitFor(() => expect(requests).toHaveLength(4));
  expect(new Set(requests.map(r => r.request_id)).size).toBe(1);
  expect(requests[0].action).toEqual({ type: "submit", value: ["a", "b"] });
});

it("shows pending feedback without claiming a correct answer", () => {
  render(<ActivityPanel run={run({ state: "submitted", attempt_id: "a", review_status: "pending" })} onChange={vi.fn()} />);
  expect(screen.getByText(/answer is saved.*review is pending/i)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Save answer" })).toBeNull();
});

it("labels diagram fields and sends hints through the persisted action", async () => {
  const user = userEvent.setup(); const changed = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(run({ revision: 2, hints: ["Follow the arrow"], hints_remaining: 0 }))));
  render(<ActivityPanel run={run({ kind: "complete_diagram", nodes: [{ id: "a", text: "Request handler" }], edges: [] })} onChange={changed} />);
  await user.type(screen.getByLabelText("Request handler"), "server");
  await user.click(screen.getByRole("button", { name: "Give me a hint" }));
  await waitFor(() => expect(changed).toHaveBeenCalled());
  expect(changed.mock.calls[0][0].hints).toEqual(["Follow the arrow"]);
});
