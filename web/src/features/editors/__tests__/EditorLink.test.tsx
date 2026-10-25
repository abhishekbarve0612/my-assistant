// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { EditorLink } from "../EditorLink";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const link = { id: "link-1", label: "Payments practice", mode: "watch", root_path: "/tmp/owner-practice/payments", state: "linked", target: { kind: "workshop", id: "workshop-1" }, workspace_id: "workspace-1", thread_id: "editor-thread", view: "shared", revealed: false, device: null, files: 3, active_path: null, problems: [], excludes: [], last_sync_at: "2026-10-24T10:00:00Z", created_at: "2026-10-24T10:00:00Z", ended_at: null };

it("never starts a check while reading linked-folder status", async () => {
  const writes: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input); if (init?.method === "POST") writes.push(url);
    if (url.endsWith("/checks")) return Response.json({ submission_id: "submission-1" }, { status: 201 });
    if (url.endsWith("/state")) return Response.json({ link, step: null, check: null, notes: [], running_turn_id: null });
    return Response.json({ link });
  });
  render(<EditorLink kind="workshop" targetId="workshop-1" />);
  await screen.findByText(/Payments practice/);
  expect(writes).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: "Check my step" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).toBe("/api/v1/ide/links/link-1/checks");
});

it("keeps an uncertain check locked across remount without resending it", async () => {
  const writes: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === "POST") { writes.push(url); throw new TypeError("lost response"); }
    if (url.endsWith("/state")) return Response.json({ link, step: null, check: null, notes: [], running_turn_id: null });
    return Response.json({ link });
  });
  const first = render(<EditorLink kind="workshop" targetId="workshop-1" />);
  await userEvent.click(await screen.findByRole("button", { name: "Check my step" }));
  await screen.findByText(/couldn't confirm/i);
  first.unmount(); render(<EditorLink kind="workshop" targetId="workshop-1" />);
  await screen.findByText(/unconfirmed/i);
  expect(screen.getByRole("button", { name: "Check my step" }).hasAttribute("disabled")).toBe(true);
  expect(writes).toHaveLength(1);
});

it("requires an explicit folder-sharing action before sending a local path", async () => {
  const posts: unknown[] = [];
  vi.stubGlobal("fetch", async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") { posts.push(JSON.parse(String(init.body))); return Response.json(link, { status: 201 }); }
    return Response.json({ link: null });
  });
  render(<EditorLink kind="workshop" targetId="workshop-1" />);
  await userEvent.click(await screen.findByText("Work in your editor", { selector: "summary" }));
  await userEvent.type(screen.getByLabelText("Practice folder on this Mac"), "/tmp/owner-practice/payments");
  expect(posts).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Share this folder read only" }));
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0]).toMatchObject({ target_kind: "workshop", target_id: "workshop-1", root_path: "/tmp/owner-practice/payments", request_id: expect.any(String) });
});
