// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MissionPanel } from "./MissionPanel";
import type { Mission } from "../../api/learningMissions";

const mission: Mission = { id: "mission", workspace_id: "w", thread_id: "t", catalog_id: "challenge-the-explanation", catalog_version: 1, title: "Challenge an explanation", fictional: true, flawed_answer_exercise: true, unavailable: false, state: "active", revision: 1, checkpoint_count: 3, checkpoint_index: 0, checkpoint: { id: "one", title: "Investigate", situation: "An assistant explanation may be wrong.", kind: "choice", choices: [{ id: "check", text: "Check the reference" }] }, history: [] };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("labels a flawed-answer exercise and only shows a consequence after saving", async () => {
  const user = userEvent.setup(); const changed = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ ...mission, revision: 2, history: [{ checkpoint_id: "one", consequence: "You checked the reference." }] })));
  render(<MissionPanel mission={mission} onChange={changed} />);
  expect(screen.getByText(/deliberately flawed explanation/i)).toBeTruthy();
  expect(screen.queryByText("You checked the reference.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Check the reference" }));
  await waitFor(() => expect(changed).toHaveBeenCalled());
  expect(changed.mock.calls[0][0].history[0].consequence).toBe("You checked the reference.");
});
it("offers conflict reload and preserves the stopped segment", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ code: "stale_revision", message: "This mission changed." }, { status: 409 })));
  render(<MissionPanel mission={{ ...mission, id: "stale" }} onChange={vi.fn()} />);
  await user.click(screen.getByRole("button", { name: "Pause mission" }));
  expect(await screen.findByRole("button", { name: "Reload saved mission" })).toBeTruthy();
});
