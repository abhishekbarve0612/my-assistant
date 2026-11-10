// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Spring");
  const thread = fake.addThread(workspace.id, "Beans", "study");
  return { workspace, thread, path: `/workspaces/${workspace.id}/threads/${thread.id}` };
}

describe("Study modes", () => {
  it("shows the modes above the chat box and switches on a tap", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => seed(f).path);
    const group = await screen.findByRole("group", { name: "Chat mode" });
    expect(group.querySelector('[aria-pressed="true"]')?.textContent).toBe("Chat");
    await user.click(await screen.findByRole("button", { name: "Ask" }));
    await waitFor(() => expect(fake.threads.find((t) => t.title === "Beans")?.mode).toBe("ask"));
    expect((await screen.findByRole("button", { name: "Ask" })).getAttribute("aria-pressed")).toBe("true");
  });

  it("keeps rules on the workspace and lets a chat use its own", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => seed(f).path);
    await user.click(await screen.findByText("Study rules"));
    await user.type(await screen.findByLabelText("New rule"), "Give feedback after every answer");
    await user.click(screen.getByRole("button", { name: "Add rule" }));
    expect(await screen.findByText("Give feedback after every answer")).toBeTruthy();
    const workspaceId = fake.workspaces.find((w) => w.title === "Spring")!.id;
    expect(fake.workspaceRules.get(workspaceId)).toEqual(["Give feedback after every answer"]);

    await user.click(screen.getByRole("button", { name: "Use different rules in this chat only" }));
    expect(await screen.findByText(/this chat only/)).toBeTruthy();
  });
});

describe("Drill me", () => {
  it("offers the drill and says what to say first", async () => {
    const user = userEvent.setup();
    renderApp("/", {}, (f) => seed(f).path);
    await user.click(await screen.findByRole("button", { name: "Drill me" }));
    expect(await screen.findByText(/Say what to drill and how many questions/)).toBeTruthy();
  });

  it("shows the drill's progress and lets him end it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      const { thread, path } = seed(f);
      thread.mode = "drill";
      f.drills.set(thread.id, { id: "d1", state: "active", subject: "Spring Core", position: 2, total: 5, tally: { correct: 1, partly: 0, wrong: 0, skipped: 0 } });
      return path;
    });
    const bar = await screen.findByRole("status", { name: "Drill progress" });
    expect(bar.textContent).toContain("question 2 of 5");
    expect(bar.textContent).toContain("1 correct");
    await user.click(screen.getByRole("button", { name: "End drill" }));
    await waitFor(() => expect(fake.requests("POST", "/threads/").filter((r) => r.path.includes("/drill/end")).length).toBe(1));
    expect((await screen.findByRole("status", { name: "Drill progress" })).textContent).toContain("ended");
  });
});

describe("Mock interview", () => {
  it("opens the interview setup for this workspace", async () => {
    const { fake } = renderApp("/", {}, (f) => seed(f).path);
    const link = await screen.findByRole("link", { name: "Mock interview" });
    const workspaceId = fake.workspaces.find((w) => w.title === "Spring")!.id;
    expect(link.getAttribute("href")).toBe(`/interview?workspace=${workspaceId}`);
  });
});
