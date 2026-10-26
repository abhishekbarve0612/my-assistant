// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(cleanup);

it("asks for recall questions from a source, which then wait for an OK", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", {}, (fake) => {
    const workspace = fake.addWorkspace("Distributed systems");
    fake.sources.push({ id: "s2", workspace_id: workspace.id, kind: "pdf", name: "paxos.pdf", folder_id: null, origin: { filename: "paxos.pdf" }, revision: "sr2", updated_at: "2026-10-22T04:00:00Z" });
    return `/workspaces/${workspace.id}/material`;
  });
  const region = await screen.findByRole("region", { name: "Sources" });
  const make = await within(region).findByRole("button", { name: "Make recall questions from paxos.pdf" });
  await user.click(make);
  expect(await within(region).findByText(/They'll wait on Practice for your OK/)).toBeTruthy();
  expect((make as HTMLButtonElement).disabled).toBe(true);
  expect(fake.learning.recall.filter((r) => r.origin.id === "s2" && r.state === "proposed")).toHaveLength(3);
});
