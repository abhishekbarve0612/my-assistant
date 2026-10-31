// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachingBoard } from "./TeachingBoard";
import type { TeachingBoardData } from "../../api/teachingBoards";

const board: TeachingBoardData = { id: "board", workspace_id: "w", thread_id: "t", title: "A request", revision: 2, unavailable: false, step: 1, step_count: 2, steps: [{ caption: "Start", visible: ["a"] }, { caption: "Connect", visible: ["a", "b", "ab"] }], nodes: [{ id: "a", label: "Browser", x: 100, y: 100 }, { id: "b", label: "Server", x: 500, y: 300 }], edges: [{ id: "ab", from_id: "a", to_id: "b", label: "request" }], marks: { labels: {}, connections: [] } };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("lets a keyboard user label and connect nodes with an equivalent text description", async () => {
  const user = userEvent.setup(); const changed = vi.fn(); const posts: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url, init) => { const body = JSON.parse(init.body); posts.push(body); return Response.json({ ...board, revision: 3 }); }));
  render(<TeachingBoard board={board} onChange={changed} />);
  expect(screen.getByText("Browser → Server: request")).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Node to label"), "b");
  await user.type(screen.getByLabelText("My label"), "Handles work");
  await user.click(screen.getByRole("button", { name: "Save my label" }));
  await waitFor(() => expect(changed).toHaveBeenCalled());
  expect(posts[0]).toMatchObject({ action: { type: "label", node_id: "b", text: "Handles work" }, expected_revision: 2 });
});
it("does not reveal a next step locally when saving fails", async () => {
  const user = userEvent.setup(); const changed = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async () => { throw Error("offline"); }));
  render(<TeachingBoard board={{ ...board, id: "failed", step: 0, steps: [board.steps[0]], nodes: [board.nodes[0]], edges: [] }} onChange={changed} />);
  await user.click(screen.getByRole("button", { name: "Next drawing step" }));
  await screen.findByRole("button", { name: "Retry saved board action" });
  expect(changed).not.toHaveBeenCalled();
  expect(screen.queryByText("Connect")).toBeNull();
});

it("replay hides later drawing elements while retaining the saved exposure description", () => {
  const view = render(<TeachingBoard board={board} onChange={vi.fn()} />);
  expect(screen.getByRole("img").textContent).toContain("Server");
  view.rerender(<TeachingBoard board={{ ...board, step: 0 }} onChange={vi.fn()} />);
  expect(screen.getByRole("img").textContent).not.toContain("Server");
  expect(screen.getByRole("region", { name: "Scrollable teaching drawing" }).tabIndex).toBe(0);
  expect(screen.getByText("Browser → Server: request")).toBeTruthy();
});
