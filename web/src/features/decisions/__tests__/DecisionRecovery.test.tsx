// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
function setup() { return renderApp("/", {}, (fake) => `/workspaces/${fake.addWorkspace("Decision recovery").id}/decisions`); }
async function fill() {
  const summary = await screen.findByText("Write down a decision");
  if (!summary.closest("details")?.open) await userEvent.click(summary);
  await userEvent.type(screen.getByLabelText("What are you deciding?"), "Which topic next?");
  await userEvent.type(screen.getByLabelText("Options"), "Queues{enter}Streams");
  await userEvent.selectOptions(screen.getByLabelText("Your choice"), "Queues");
  await userEvent.type(screen.getByLabelText("What you're assuming"), "I have a week");
}

it("recovers a complete decision draft after navigation without creating it", async () => {
  const { fake } = setup(); await fill();
  await userEvent.type(screen.getByLabelText("What you expect to happen"), "Learn the basics");
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Decision recovery/ }));
  await userEvent.click(await screen.findByRole("link", { name: "Decisions" }));
  await screen.findByText("Write down a decision");
  expect((screen.getByLabelText("What are you deciding?") as HTMLInputElement).value).toBe("Which topic next?");
  expect((screen.getByLabelText("Your choice") as HTMLSelectElement).value).toBe("Queues");
  expect((screen.getByLabelText("What you expect to happen") as HTMLTextAreaElement).value).toBe("Learn the basics");
  expect(fake.requests("POST", "/workspaces/w1/decisions")).toHaveLength(0);
});

it("locks decision inputs during submission and retains refused writing", async () => {
  const { fake } = setup(); await fill();
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "POST" && String(path).endsWith("/decisions") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Save decision" }));
  const field = screen.getByLabelText("What are you deciding?");
  expect(field.matches(":disabled")).toBe(true);
  finish!(Response.json({ code: "invalid", message: "Decision refused." }, { status: 422 }));
  await screen.findByText(/Decision refused/);
  expect((field as HTMLInputElement).value).toBe("Which topic next?");
});

it("keeps the same decision request identity after an explicit retry", async () => {
  const { fake } = setup(); await fill();
  fake.failNext("POST /workspaces/w1/decisions", { status: 422, message: "Try again." });
  await userEvent.click(screen.getByRole("button", { name: "Save decision" }));
  await screen.findByText(/Try again/);
  const first = fake.requests("POST", "/workspaces/w1/decisions")[0].body?.request_id;
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Decision recovery/ }));
  await userEvent.click(await screen.findByRole("link", { name: "Decisions" }));
  await screen.findByText("Write down a decision");
  await userEvent.click(screen.getByRole("button", { name: "Save decision" }));
  await waitFor(() => expect(fake.requests("POST", "/workspaces/w1/decisions")).toHaveLength(2));
  expect(fake.requests("POST", "/workspaces/w1/decisions")[1].body?.request_id).toBe(first);
});

it("recovers an unfinished decision review and its assumption choices", async () => {
  setup(); await fill();
  await userEvent.click(screen.getByRole("button", { name: "Save decision" }));
  const card = await screen.findByRole("article", { name: "Which topic next?" });
  await userEvent.click(within(card).getByRole("button", { name: "Review it" }));
  await userEvent.type(within(card).getByLabelText("What happened?"), "I needed more time");
  await userEvent.click(within(card).getByRole("checkbox", { name: "I have a week" }));
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Decision recovery/ }));
  await userEvent.click(await screen.findByRole("link", { name: "Decisions" }));
  expect((await screen.findByLabelText("What happened?") as HTMLTextAreaElement).value).toBe("I needed more time");
  expect((screen.getByRole("checkbox", { name: "I have a week" }) as HTMLInputElement).checked).toBe(false);
});
