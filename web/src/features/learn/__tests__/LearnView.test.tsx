// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { LearnView } from "../LearnView";
import type { ShellData } from "../../workspaces/WorkspaceShell";
import { listProjectSessions } from "../../../api/projectPractice";
vi.mock("../../maps/MapPanel", () => ({ MapPanel: ({ workspaceId, focusTopic }: { workspaceId: string; focusTopic: string | null }) => <section aria-label="Learning map">{workspaceId}:{focusTopic ?? "no topic"}</section> }));
vi.mock("../../../api/projectPractice", () => ({ listProjectSessions: vi.fn().mockResolvedValue({ items: [], active: null }) }));
afterEach(() => { cleanup(); vi.clearAllMocks(); window.history.replaceState(null, "", "/"); });
const data = { workspaces: [{ id: "java/work", title: "Java" }], workspacesError: null, reloadWorkspaces: vi.fn(), providerMode: "demo", addWorkspace: vi.fn() } as unknown as ShellData;
const two = { ...data, workspaces: [{ id: "java/work", title: "Java" }, { id: "sys", title: "Systems" }] } as unknown as ShellData;
it("picks the only workspace without asking", () => {
  render(<LearnView data={data} />);
  expect(screen.getByRole("link", { name: "Open workshops" }).getAttribute("href")).toBe("/workspaces/java%2Fwork/workshops");
});
it("requires an explicit workspace then links each native activity without starting anything", async () => {
  render(<LearnView data={two} />);
  expect(screen.queryByRole("link", { name: "Solve a DSA problem" })).toBeNull();
  expect(screen.getByText(/Choose a workspace to open an activity/)).toBeTruthy();
  expect(screen.queryAllByText("Choose a learning workspace above.")).toHaveLength(0);
  await userEvent.selectOptions(screen.getByLabelText("Learning workspace"), "java/work");
  const links = { "Open DSA setup": "/dsa?workspace=java%2Fwork", "Open interview setup": "/interview?workspace=java%2Fwork", "Explore project tasks": "/projects?workspace=java%2Fwork", "Open scenario labs": "/workspaces/java%2Fwork/practice?lab=", "Open workshops": "/workspaces/java%2Fwork/workshops", "Open workspace conversation": "/workspaces/java%2Fwork" };
  for (const [name, path] of Object.entries(links)) expect(screen.getByRole("link", { name }).getAttribute("href")).toBe(path);
  expect(listProjectSessions).toHaveBeenCalledTimes(1);
});
it("keeps missing and failed workspace reads explicit and retries only on click", async () => {
  const reload = vi.fn().mockResolvedValue(undefined);
  const view = render(<LearnView data={{ ...data, workspaces: null, workspacesError: "Couldn't load workspaces.", reloadWorkspaces: reload }} />);
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(reload).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Retry workspaces" }));
  expect(reload).toHaveBeenCalledTimes(1);
  view.rerender(<LearnView data={{ ...data, workspaces: [] }} />);
  expect(screen.getByRole("link", { name: "Create a workspace" }).getAttribute("href")).toBe("/workspaces");
});
it("removes scoped destinations when the chosen workspace disappears", async () => {
  const view = render(<LearnView data={data} />);
  await userEvent.selectOptions(screen.getByLabelText("Learning workspace"), "java/work");
  expect(screen.getByRole("link", { name: "Open workshops" })).toBeTruthy();
  view.rerender(<LearnView data={{ ...data, workspaces: [] }} />);
  expect(screen.queryByRole("link", { name: "Open workshops" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Open workspace conversation" })).toBeNull();
  expect(screen.getByRole("option", { name: "Workspace unavailable" })).toBeTruthy();
});


it("preserves explicit map topic links and clears the old topic when switching workspace", async () => {
  window.history.replaceState(null, "", "/learn?workspace=sys&topic=topic-one");
  render(<LearnView data={two} />);
  expect((screen.getByLabelText("Learning workspace") as HTMLSelectElement).value).toBe("sys");
  expect(screen.getByRole("region", { name: "Learning map" }).textContent).toBe("sys:topic-one");
  await userEvent.selectOptions(screen.getByLabelText("Learning workspace"), "java/work");
  expect(screen.getByRole("region", { name: "Learning map" }).textContent).toBe("java/work:no topic");
});
