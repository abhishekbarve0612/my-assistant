// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ProjectTaskWriter } from "../ProjectTaskWriter";
import { dropProjectDraft, listProjectDrafts, writeProjectTask, type ProjectDraft } from "../../../api/projectPractice";
vi.mock("../../../api/projectPractice", () => ({ listProjectDrafts: vi.fn(), writeProjectTask: vi.fn(), dropProjectDraft: vi.fn(), getProjectDraft: vi.fn() }));
afterEach(() => { cleanup(); localStorage.clear(); vi.resetAllMocks(); });
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>((r) => { resolve = r; }); return { promise, resolve }; }
const draft: ProjectDraft = { id: "draft-new", workspace_id: "w", module_id: "m", task_id: "task-new", ask: "Practise queues", state: "preparing", problem: null, original_is_answer: false, task: null, created_at: "2026-10-25T00:00:00Z", updated_at: "2026-10-25T00:00:00Z" };
const props = { moduleId: "m", workspaceId: "w", locked: false, onStart: vi.fn(), onTasksChanged: vi.fn() };
it("keeps the successfully created preparing draft when an older initial list arrives", async () => {
  const oldList = deferred<ProjectDraft[]>();
  vi.mocked(listProjectDrafts).mockReturnValue(oldList.promise);
  vi.mocked(writeProjectTask).mockResolvedValue(draft);
  render(<ProjectTaskWriter {...props} />);
  await userEvent.type(screen.getByLabelText("What would you like to practise?"), draft.ask);
  await userEvent.click(screen.getByRole("button", { name: "Write me a task" }));
  await screen.findByText("Writing it…");
  await act(async () => { oldList.resolve([]); await oldList.promise; });
  expect(screen.getByText("Writing it…")).toBeTruthy();
  expect(screen.getByRole("heading", { name: draft.ask })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Check original task request" })).toBeNull();
});
it("does not resurrect a dropped draft when a list started before the drop completes", async () => {
  const oldList = deferred<ProjectDraft[]>();
  vi.mocked(listProjectDrafts).mockResolvedValueOnce([draft]).mockReturnValueOnce(oldList.promise);
  vi.mocked(dropProjectDraft).mockResolvedValue({ ...draft, state: "dropped" });
  render(<ProjectTaskWriter {...props} />);
  await userEvent.click(await screen.findByRole("button", { name: "Refresh saved tasks" }));
  await userEvent.click(await screen.findByRole("button", { name: "Drop prepared task" }));
  expect(screen.queryByRole("heading", { name: draft.ask })).toBeNull();
  await act(async () => { oldList.resolve([draft]); await oldList.promise; });
  expect(screen.queryByRole("heading", { name: draft.ask })).toBeNull();
});
