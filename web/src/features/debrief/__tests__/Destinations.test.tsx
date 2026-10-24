// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
import type { DebriefTask } from "../../../api/debrief";
import { DebriefTaskDestination } from "../DebriefTaskDestination";
import { CommissionCard } from "../../today/CommissionCard";
import { sampleAction } from "../../../api/fake";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });
const task = (kind: string, id: string) => ({ workspace_id: "w/1", refs: [{ kind, id }], kind: "retry" } as DebriefTask);
it("retains exact interview and repair targets and does not misroute labs", () => {
  const view = render(<DebriefTaskDestination task={task("interview_question", "q/1")} />);
  expect(screen.getByRole("link").getAttribute("href")).toBe("/interview?workspace=w%2F1&question=q%2F1");
  view.rerender(<DebriefTaskDestination task={task("misconception", "m/1")} />);
  expect(screen.getByRole("link").getAttribute("href")).toContain("misconception=m%2F1");
  view.rerender(<DebriefTaskDestination task={task("lab", "latency")} />);
  expect(screen.getByRole("link", { name: "Open scenario lab" }).getAttribute("href")).toBe("/workspaces/w%2F1/practice?lab=latency");
});
it("starts the exact cited interview question in practice mode only after an explicit click", async () => {
  const { fake } = renderApp("/interview", {}, (f) => {
    const wrong = f.addWorkspace("Another subject"); const w = f.addWorkspace("Algorithms");
    f.interview.addQuestion("An unrelated question"); const q = f.interview.addQuestion("Explain this cited question");
    expect(w.id).not.toBe(wrong.id);
    return `/interview?workspace=${w.id}&question=${q.id}`;
  });
  await screen.findByText("Explain this cited question");
  expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("practice");
  expect(fake.requests("POST", "/interview/sessions")).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Start interview" }));
  await waitFor(() => expect(fake.requests("POST", "/interview/sessions")).toHaveLength(1));
  const body = fake.requests("POST", "/interview/sessions")[0].body;
  expect(body?.workspace_id).toBe(fake.workspaces[1].id);
  expect(body?.question_ids).toEqual([fake.interview.questions[1].id]);
  expect(body?.mode).toBe("practice");
});
it("opens the cited misconception without substituting another item", async () => {
  renderApp("/today", {}, (f) => {
    const w = f.addWorkspace("Algorithms");
    f.adaptive.addMisconception(w.id, "Another misconception", { state: "open" });
    const target = f.adaptive.addMisconception(w.id, "The cited misconception", { state: "open" });
    return `/workspaces/${w.id}/practice?misconception=${target.id}`;
  });
  await screen.findByRole("heading", { name: "The cited misconception" });
  expect(screen.queryByRole("heading", { name: "Another misconception" })).toBeNull();
});
it("does not start an unrelated interview when the cited question is unavailable", async () => {
  const { fake } = renderApp("/interview", {}, (f) => {
    const w = f.addWorkspace("Algorithms"); f.interview.addQuestion("Another question");
    return `/interview?workspace=${w.id}&question=deleted`;
  });
  await screen.findByText(/cited question isn't available/);
  expect(screen.getByRole("button", { name: "Start interview" }).matches(":disabled")).toBe(true);
  expect(fake.requests("POST", "/interview/sessions")).toHaveLength(0);
});

it("keeps the same exact destination when a debrief task is in the shared day plan", () => {
  const action = sampleAction({ workspace_id: "w/1", refs: [{ kind: "dsa_problem", id: "p/1" }] });
  render(<CommissionCard action={action} onChange={vi.fn()} />);
  expect(screen.getByRole("link", { name: "Open practice" }).getAttribute("href")).toBe("/dsa?workspace=w%2F1&problem=p%2F1");
});

it("requires an explicit workspace choice when a target's owning workspace is unavailable", async () => {
  const { fake } = renderApp("/interview", {}, (f) => {
    f.addWorkspace("Another subject"); const q = f.interview.addQuestion("Cited question");
    return `/interview?workspace=removed&question=${q.id}`;
  });
  await screen.findByText("Cited question");
  expect(screen.getByRole("button", { name: "Start interview" }).matches(":disabled")).toBe(true);
  await userEvent.selectOptions(screen.getByLabelText("Workspace"), fake.workspaces[0].id);
  await waitFor(() => expect(screen.getByRole("button", { name: "Start interview" }).matches(":disabled")).toBe(false));
});
