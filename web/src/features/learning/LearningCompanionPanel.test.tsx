// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LearningCompanionPanel } from "./LearningCompanionPanel";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });
it("shows a mission's assessed activity once after reloading saved learning state", async () => {
  const activity = { id: "child", workspace_id: "w", kind: "choose", prompt: "Which conclusion follows?", state: "ready", revision: 1, hints: [], hints_remaining: 0, attempt_id: null, feedback: null, choices: [{ id: "yes", text: "Supported" }, { id: "no", text: "Unsupported" }] };
  const mission = { id: "mission", workspace_id: "w", thread_id: "t", title: "An investigation", state: "active", revision: 2, checkpoint_index: 1, checkpoint_count: 3, unavailable: false, history: [], checkpoint: { id: "check", kind: "activity", title: "Check the conclusion", situation: "Consider the supplied evidence.", activity } };
  let advanced = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(url.includes("capabilities") ? { learning: true, visual: true } : url.includes("learning-state") ? { activity, mission: advanced ? { ...mission, checkpoint: { id: "next", kind: "choice", title: "Choose a next step", situation: "Ready to move on.", choices: [] }, history: [{ checkpoint_id: "check", consequence: "Answer saved.", activity_run_id: activity.id }] } : mission, board: null, learn: null, stuck: null } : { items: [] })));
  const view = render(<LearningCompanionPanel workspaceId="w" threadId="t" />);
  await userEvent.setup().click(await screen.findByText("Practice & learning help"));
  await screen.findByText("An investigation");
  expect(screen.getAllByRole("heading", { name: "Which conclusion follows?" })).toHaveLength(1);
  expect(screen.getAllByRole("button", { name: "Save answer" })).toHaveLength(1);
  advanced = true;
  view.rerender(<LearningCompanionPanel workspaceId="w" threadId="t" refreshKey={1} />);
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Which conclusion follows?" })).toBeNull());
});
