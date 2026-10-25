// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const task = { id: "bazaar.payments.build", written_by: "catalogue", kind: "build", title: "Write a payment adapter", brief: "Model one payment provider.", minutes: 20, teaches: ["Adapter"], steps: [{ title: "Define adapter", task: "Add an adapter interface", files: ["payments/Payment.java"] }], project: "Bazaar", module: "Payments", done_recently: false };
const generated = { ...task, id: "bazaar.payments.mine-123", written_by: "assistant", title: "Compare payment providers" };
function setup(loseStart = false) {
  const starts: Record<string, unknown>[] = []; let session: Record<string, unknown> | null = null;
  const app = renderApp("/projects", {}, (fake) => {
    const workspace = fake.addWorkspace("Java practice");
    const original = fake.fetch;
    vi.spyOn(fake, "fetch").mockImplementation(async (input, init) => {
      const path = String(input).replace("/api/v1", "").split("?")[0];
      if (path === "/practice/projects") return Response.json({ items: [{ id: "bazaar", title: "Bazaar", summary: "A shop codebase", stack: "Spring Boot", modules: 1, tasks: 1, build: "gradle build", run: "gradle bootRun" }] });
      if (path === "/practice/tasks") return Response.json({ items: [task, generated] });
      if (path === "/practice/drafts") return Response.json({ items: [] });
      if (path === "/practice/sessions" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)); starts.push(body);
        session = { id: "practice-1", workspace_id: workspace.id, task_id: body.task_id, written_by: body.task_id === generated.id ? "assistant" : "catalogue", project_id: "bazaar", module_id: "bazaar.payments", kind: "build", title: "Write a payment adapter", folder: "/tmp/practice/payment-adapter", state: "active", thread_id: "task-chat", link_id: "task-link", workshop: { id: "task-workshop", state: "active", steps: [] }, scope: ["payments/"], reading: ["payments/Payment.java"], stale: false, created_at: "2026-10-24T10:00:00Z", ended_at: null };
        if (loseStart && starts.length === 1) throw new TypeError("lost response");
        return Response.json(session, { status: 201 });
      }
      if (path === "/practice/sessions") return Response.json({ items: session ? [session] : [], active: session });
      if (path === "/practice/sessions/practice-1") return Response.json(session);
      return original(input, init);
    });
    return `/projects?workspace=${workspace.id}`;
  });
  return { ...app, starts };
}

it("lists reusable catalogue and assistant-written tasks without starting one on read", async () => {
  const { starts } = setup();
  await screen.findByRole("heading", { name: "Compare payment providers" });
  expect(screen.getByText("Written for you")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Write a payment adapter" })).toBeTruthy();
  expect(starts).toHaveLength(0);
});

it("starts the selected task in its explicit workspace and opens the copied-folder session", async () => {
  const { starts } = setup();
  await userEvent.click(await screen.findByRole("button", { name: "Start Write a payment adapter" }));
  await screen.findByText("/tmp/practice/payment-adapter");
  expect(window.location.pathname).toBe("/projects/sessions/practice-1");
  expect(starts).toHaveLength(1);
  expect(starts[0]).toMatchObject({ task_id: task.id, workspace_id: expect.any(String), request_id: expect.any(String) });
});

it("requires explicit recovery and keeps the original start identity after a lost response", async () => {
  const { starts } = setup(true);
  await userEvent.click(await screen.findByRole("button", { name: "Start Write a payment adapter" }));
  await screen.findByText(/couldn't confirm/i);
  expect(starts).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Check original task start" }));
  await waitFor(() => expect(starts).toHaveLength(2));
  expect(starts[1]).toEqual(starts[0]);
  await screen.findByText("/tmp/practice/payment-adapter");
});
