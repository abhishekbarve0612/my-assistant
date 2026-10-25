// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { sampleAction } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seedInbox() {
  return renderApp("/inbox", {}, (fake) => {
    const workspace = fake.addWorkspace("Distributed systems");
    fake.proposals.push({ id: "pp1", field: "goals", value: ["Finish the Raft paper"], reason: "You mentioned it twice this week.", origin_message_id: null, created_at: "2026-10-22T04:00:00Z" });
    fake.actions.push(sampleAction({ id: "a1", workspace_id: workspace.id }));
  });
}

const item = async (name: RegExp) => (await screen.findByRole("article", { name })) as HTMLElement;

describe("inbox", () => {
  it("accepts a proposal in one action", async () => {
    const user = userEvent.setup();
    const { fake } = seedInbox();
    await user.click(within(await item(/goals/i)).getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(screen.queryByRole("article", { name: /goals/i })).toBeNull());
    expect(fake.profile.goals).toEqual(["Finish the Raft paper"]);
  });

  it("accepts a suggested action in one action", async () => {
    const user = userEvent.setup();
    const { fake } = seedInbox();
    await user.click(within(await item(/split-vote/i)).getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(fake.actions[0].state).toBe("accepted"));
    expect(fake.requests("POST", "/actions/a1/transitions")[0].body).toMatchObject({ state: "accepted", expected_revision: "r1" });
  });

  it("corrects an item and accepts the correction in one save", async () => {
    const user = userEvent.setup();
    const { fake } = seedInbox();
    const card = await item(/split-vote/i);
    await user.click(within(card).getByRole("button", { name: "Correct" }));
    const title = within(card).getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Draw one split vote");
    await user.clear(within(card).getByLabelText("Minutes"));
    await user.type(within(card).getByLabelText("Minutes"), "10");
    await user.click(within(card).getByRole("button", { name: "Save and accept" }));
    await waitFor(() => expect(fake.actions[0].state).toBe("accepted"));
    expect(fake.actions[0]).toMatchObject({ title: "Draw one split vote", minutes: 10 });
  });

  it("corrects a proposal's value before accepting it", async () => {
    const user = userEvent.setup();
    const { fake } = seedInbox();
    const card = await item(/goals/i);
    await user.click(within(card).getByRole("button", { name: "Correct" }));
    const value = within(card).getByLabelText("Goals, one per line");
    await user.clear(value);
    await user.type(value, "Finish Raft by Sunday");
    await user.click(within(card).getByRole("button", { name: "Save and accept" }));
    await waitFor(() => expect(fake.profile.goals).toEqual(["Finish Raft by Sunday"]));
  });

  it("lets an item go without accepting it", async () => {
    const user = userEvent.setup();
    const { fake } = seedInbox();
    await user.click(within(await item(/split-vote/i)).getByRole("button", { name: "Not now" }));
    await waitFor(() => expect(fake.actions[0].state).toBe("dropped"));
    await user.click(within(await item(/goals/i)).getByRole("button", { name: "Not now" }));
    expect(await screen.findByText(/nothing waiting/i)).toBeTruthy();
    expect(fake.profile.goals).toEqual([]);
  });
});

it("refreshes open Inbox after confirmed assistant changes", async () => {
  const { act } = await import("@testing-library/react");
  const { fake } = renderApp("/inbox");
  await screen.findByText("Nothing waiting");
  fake.proposals.push({ id: "new-reply-proposal", field: "goals", value: ["Learn queues"], reason: "From your latest reply", origin_message_id: null, created_at: "2026-10-25T04:00:00Z" });
  act(() => window.dispatchEvent(new Event("assistant:records-changed")));
  await screen.findByRole("article", { name: /goals/i });
});
