// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError } from "../../../api/client";
import { listProjectSessions, type ProjectSession } from "../../../api/projectPractice";
import { ActiveProjectSession } from "../ActiveProjectSession";
vi.mock("../../../api/projectPractice", () => ({ listProjectSessions: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });
const session = { id: "exact/session", title: "Build a cache", workspace_id: "w", state: "active" } as ProjectSession;
it("keeps empty project discovery out of conversations while retaining an active task", async () => {
  vi.mocked(listProjectSessions).mockResolvedValue({ items: [], active: null });
  const view = render(<ActiveProjectSession workspaceId="w" hideWhenEmpty />);
  await act(async () => {});
  expect(screen.queryByRole("region", { name: "Active project task" })).toBeNull();
  vi.mocked(listProjectSessions).mockResolvedValue({ items: [], active: session });
  view.rerender(<ActiveProjectSession workspaceId="other" hideWhenEmpty />);
  await act(async () => {});
  expect(screen.queryByRole("link")).toBeNull();
  view.rerender(<ActiveProjectSession workspaceId="w" hideWhenEmpty />);
  expect(await screen.findByRole("link", { name: "Continue Build a cache" })).toBeTruthy();
});
it("links the global active session exactly and refreshes explicitly", async () => {
  vi.mocked(listProjectSessions).mockResolvedValue({ items: [], active: session });
  render(<ActiveProjectSession />);
  expect((await screen.findByRole("link", { name: "Continue Build a cache" })).getAttribute("href")).toBe("/projects/sessions/exact%2Fsession");
  expect(listProjectSessions).toHaveBeenCalledTimes(1);
  await userEvent.click(screen.getByRole("button", { name: "Refresh active project task" }));
  expect(listProjectSessions).toHaveBeenCalledTimes(2);
});
it("hides active work from other workspaces", async () => {
  vi.mocked(listProjectSessions).mockResolvedValue({ items: [], active: session });
  render(<ActiveProjectSession workspaceId="other" />);
  await vi.waitFor(() => expect(listProjectSessions).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole("link")).toBeNull();
});
it("shows read failures with retry but quietly handles an explicit old-server 404", async () => {
  vi.mocked(listProjectSessions).mockRejectedValueOnce(new Error("Offline"));
  const view = render(<ActiveProjectSession />);
  await screen.findByText("Couldn't check active project tasks.");
  vi.mocked(listProjectSessions).mockRejectedValueOnce(new ApiError({ code: "not_found", message: "Missing" }, 404));
  await userEvent.click(screen.getByRole("button", { name: "Refresh active project task" }));
  await vi.waitFor(() => expect(screen.queryByText("Couldn't check active project tasks.")).toBeNull());
  view.unmount();
});
it("does not silence authorization failures or show stale workspace results after navigation", async () => {
  vi.mocked(listProjectSessions).mockResolvedValueOnce({ items: [], active: session });
  const view = render(<ActiveProjectSession workspaceId="w" />);
  await screen.findByRole("link", { name: "Continue Build a cache" });
  vi.mocked(listProjectSessions).mockRejectedValueOnce(new ApiError({ code: "forbidden", message: "Private" }, 403));
  view.rerender(<ActiveProjectSession workspaceId="other" />);
  expect(screen.queryByRole("link")).toBeNull();
  await screen.findByText("Couldn't check active project tasks.");
});
