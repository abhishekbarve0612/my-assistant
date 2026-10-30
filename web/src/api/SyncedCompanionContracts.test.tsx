// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import recorded from "./__fixtures__/companion-contract.json";
import { FakeServer } from "./fake";
import { activityCatalog, newActivity, type Activity } from "./learningActivities";
import { ActivityPanel } from "../features/learning/ActivityPanel";
import { renderApp, seedThread } from "../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("renders every real backend activity format without private evaluator fields", () => {
  for (const run of Object.values(recorded.runs)) {
    const view = render(<ActivityPanel key={run.id} run={run as Activity} onChange={vi.fn()} />);
    expect(screen.getByRole("heading", { name: run.prompt })).toBeTruthy();
    expect("solution" in run || "rubric" in run).toBe(false);
    view.unmount();
  }
});
it("uses the recorded catalog and public format in the fake API", async () => {
  const fake = new FakeServer(); fake.learningActivities.enabled = true; vi.stubGlobal("fetch", fake.fetch);
  expect(await activityCatalog()).toEqual(recorded.catalog);
  const run = await newActivity({ workspace_id: "w", thread_id: "t", kind: "order", fixture_id: "handshake", request_id: "new" });
  expect(run.prompt).toBe(recorded.runs.handshake.prompt);
  expect(run.items).toEqual(recorded.runs.handshake.items);
});
it("keeps practice optional and leaves the message draft alone", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, fake => { fake.learningActivities.enabled = true; const { workspace, thread } = seedThread(fake); return `/workspaces/${workspace.id}/threads/${thread.id}`; });
  const message = await screen.findByLabelText("Message"); await user.type(message, "My unfinished question");
  expect(screen.queryByRole("heading", { name: recorded.runs["queue-order"].prompt })).toBeNull();
  await user.click(await screen.findByText("Practice & learning help"));
  await user.selectOptions(await screen.findByLabelText("Authored starter"), "queue-order");
  await user.click(screen.getByRole("button", { name: "Open starter" }));
  expect(await screen.findByRole("heading", { name: recorded.runs["queue-order"].prompt })).toBeTruthy();
  expect((message as HTMLTextAreaElement).value).toBe("My unfinished question");
});
