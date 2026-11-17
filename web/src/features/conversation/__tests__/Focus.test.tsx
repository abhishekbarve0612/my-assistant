// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Spring");
  const thread = fake.addThread(workspace.id, "Transactions");
  return { workspace, thread, path: `/workspaces/${workspace.id}/threads/${thread.id}` };
}

const focus = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
  await userEvent.click(await screen.findByRole("button", { name: "Conversation settings" }));
  return screen.findByRole("region", { name: "Session focus" });
};

describe("Session focus", () => {
  it("sets an aim for the session and marks how it went", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => seed(f).path);
    const panel = await focus();
    await user.type(await within(panel).findByLabelText("What do you want from this session?"), "Understand propagation levels");
    await user.click(within(panel).getByRole("button", { name: "Set aim" }));
    expect(await within(panel).findByText("Understand propagation levels")).toBeTruthy();

    await user.click(within(panel).getByRole("button", { name: "Partly" }));
    expect(await within(panel).findByText(/Last aim: Understand propagation levels · partly done/)).toBeTruthy();
    expect(fake.requests("POST", "/threads/")[0]?.body).toMatchObject({ status: "partly" });
  });

  it("parks a tangent only when he taps, and turns it into a to-do", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const { thread, path } = seed(f);
      f.focus.offerTangent(thread.id, "Kafka exactly-once delivery");
      return path;
    });
    const panel = await focus();
    const offer = await within(panel).findByRole("group", { name: "Offer to park a tangent" });
    expect(fake.focus.tangents[0].state).toBe("proposed");
    await user.click(within(offer).getByRole("button", { name: "Park it" }));
    await waitFor(() => expect(fake.focus.tangents[0].state).toBe("parked"));
    expect(within(panel).queryByRole("group", { name: "Offer to park a tangent" })).toBeNull();

    await user.click(within(panel).getByText("Parked (1)"));
    await user.click(within(panel).getByRole("button", { name: "Make a to-do" }));
    await waitFor(() => expect(fake.actions.map((a) => a.title)).toContain("Kafka exactly-once delivery"));
    expect(fake.focus.tangents[0]).toMatchObject({ state: "converted", converted_kind: "todo" });
  });

  it("parks his own side question and starts a thread for it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => seed(f).path);
    const panel = await focus();
    await user.click(within(panel).getByText("Parked"));
    await user.type(within(panel).getByLabelText("Park a side question"), "Outbox pattern");
    await user.click(within(panel).getByRole("button", { name: "Park" }));
    await user.click(await within(panel).findByRole("button", { name: "New conversation" }));
    expect(await screen.findByRole("link", { name: /Outbox pattern/ })).toBeTruthy();
    expect(fake.threads.map((t) => t.title)).toContain("Outbox pattern");
  });

  it("remembers a preference only when he confirms it, and he can remove it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const { workspace, path } = seed(f);
      f.focus.proposePreference(workspace.id, { preset: "shorter" });
      return path;
    });
    const panel = await focus();
    const offer = await within(panel).findByRole("group", { name: "Suggested explanation preference" });
    expect(within(offer).getByText("Keep answers shorter.")).toBeTruthy();
    await user.click(within(offer).getByRole("button", { name: "Remember" }));
    await waitFor(() => expect(fake.focus.preferences[0].state).toBe("active"));

    await user.click(within(panel).getByText("How I explain things (1)"));
    await user.click(within(panel).getByRole("button", { name: "Code first" }));
    await waitFor(() => expect(fake.focus.preferences.filter((p) => p.state === "active")).toHaveLength(2));
    const shorter = within(panel).getByText("Keep answers shorter.").closest("li") as HTMLElement;
    await user.click(within(shorter).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(fake.focus.preferences[0].state).toBe("removed"));
  });

  it("offers a thinking partner for a new thread", async () => {
    renderApp("/", {}, (f) => seed(f).path);
    await userEvent.click(await screen.findByRole("button", { name: "Conversation options" }));
    await userEvent.click(await screen.findByRole("button", { name: "New conversation" }));
    const picker = await screen.findByLabelText("Start as");
    expect(within(picker).getByRole("option", { name: "Thinking partner" })).toBeTruthy();
  });
});

it('accepts pasted workspace instructions as proposals until explicitly confirmed',async () => {
  const user=userEvent.setup();
  const {fake}=renderApp('/',{},f=>seed(f).path);
  const panel=await focus();
  await user.click(within(panel).getByText('How I explain things'));
  await user.type(within(panel).getByLabelText('Custom explanation preference'),'Give hints first; show solutions when I ask.');
  await user.click(within(panel).getByRole('button',{name:'Propose preference'}));
  await waitFor(()=>expect(fake.focus.preferences[0]?.state).toBe('proposed'));
  await user.click(within(panel).getByRole('button',{name:'Remember'}));
  await waitFor(()=>expect(fake.focus.preferences[0].state).toBe('active'));
});
