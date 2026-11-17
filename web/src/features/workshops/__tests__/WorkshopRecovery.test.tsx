// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
function setup() { return renderApp("/", {}, (fake) => {
  fake.workshops.nextPlan = [{ title: "Build a queue", task: "Implement a queue", checks: ["FIFO order"], hints: ["a", "b", "c"], reference: "Use a list" }];
  return `/workspaces/${fake.addWorkspace("Workshop recovery").id}/workshops`;
}); }
async function leaveAndReturn() {
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Workshop recovery/ }));
  await userEvent.click(await screen.findByRole("link", { name: "Workshops" }));
}
async function start() {
  await userEvent.click(await screen.findByText("Start a workshop"));
  await userEvent.type(screen.getByLabelText("What do you want to build?"), "A durable queue");
  await userEvent.click(screen.getByRole("button", { name: "Plan it with me" }));
  return screen.findByLabelText("Your work for this step");
}

it("recovers the project brief and owner-written steps without starting a workshop", async () => {
  const { fake } = setup();
  await userEvent.click(await screen.findByText("Start a workshop"));
  await userEvent.type(screen.getByLabelText("What do you want to build?"), "My queue project");
  await userEvent.click(screen.getByLabelText("I'll write the steps myself"));
  await userEvent.type(screen.getByLabelText("Step title"), "Queue storage");
  await userEvent.type(screen.getByLabelText("What to build"), "Store messages");
  await leaveAndReturn();
  await screen.findByText("Start a workshop");
  expect((screen.getByLabelText("What do you want to build?") as HTMLInputElement).value).toBe("My queue project");
  expect((screen.getByLabelText("Step title") as HTMLInputElement).value).toBe("Queue storage");
  expect(fake.requests("POST", "/workspaces/w1/workshops")).toHaveLength(0);
});

it("recovers code and submission type for the same workshop step", async () => {
  setup();
  await userEvent.type(await start(), "Queue implementation in progress");
  await userEvent.selectOptions(screen.getByLabelText("It's"), "diff");
  await leaveAndReturn();
  expect((await screen.findByLabelText("Your work for this step") as HTMLTextAreaElement).value).toBe("Queue implementation in progress");
  expect((screen.getByLabelText("It's") as HTMLSelectElement).value).toBe("diff");
});

it("locks submitted code while waiting and keeps a refused submission", async () => {
  const { fake } = setup();
  const input = await start(); await userEvent.type(input, "My submitted implementation");
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "POST" && String(path).includes("/workshop-steps/") && String(path).endsWith("/submissions") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Submit for review" }));
  expect(input.matches(":disabled")).toBe(true);
  finish!(Response.json({ code: "invalid", message: "Submission refused." }, { status: 422 }));
  await screen.findByText("Submission refused.");
  expect((input as HTMLTextAreaElement).value).toBe("My submitted implementation");
});

it("confirms archiving a named workshop before hiding its work", async () => {
  const { fake } = setup(); await start();
  await userEvent.click(screen.getByRole("button", { name: "Archive" }));
  const dialog = screen.getByRole("dialog", { name: "Archive A durable queue?" });
  expect(fake.requests("POST", "/workshops/").filter((request) => request.path.endsWith("/archive"))).toHaveLength(0);
  await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("article", { name: "A durable queue" })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Archive" }));
  await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Archive workshop" }));
  expect(await screen.findByText("No workshops yet")).toBeTruthy();
});
