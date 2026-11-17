// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
function setup() { return renderApp("/", {}, (fake) => `/workspaces/${fake.addWorkspace("Practice recovery").id}/practice`); }
it("reveals the improved-answer editor and returns focus on cancel without discarding writing", async () => {
  renderApp("/", {}, fake => {
    const workspace = fake.addWorkspace("Practice focus");
    fake.learning.addAttempt(workspace.id, { prompt: "Explain the invariant", answer: "My first attempt" });
    return `/workspaces/${workspace.id}/practice`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Improve this answer" }));
  const answer = screen.getByLabelText("Your improved answer");
  expect(document.activeElement).toBe(answer);
  await userEvent.type(answer, " with a clearer invariant");
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Improve this answer" }));
  await userEvent.click(screen.getByRole("button", { name: "Improve this answer" }));
  expect((screen.getByLabelText("Your improved answer") as HTMLTextAreaElement).value).toContain("with a clearer invariant");
});
it("recovers the practice question, answer and hint count after navigation", async () => {
  const { fake } = setup();
  await userEvent.type(await screen.findByLabelText("Question or task"), "Explain leader election");
  await userEvent.type(screen.getByLabelText("Your answer"), "A majority chooses one candidate");
  await userEvent.clear(screen.getByLabelText("Hints used")); await userEvent.type(screen.getByLabelText("Hints used"), "2");
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Practice recovery/ }));
  await userEvent.click((await screen.findAllByRole("link", { name: "Practice" })).find(link => link.getAttribute("href") !== "/learn")!);
  expect((await screen.findByLabelText("Your answer") as HTMLTextAreaElement).value).toBe("A majority chooses one candidate");
  expect((screen.getByLabelText("Hints used") as HTMLInputElement).value).toBe("2");
  expect(fake.requests("POST", "/workspaces/w1/attempts")).toHaveLength(0);
});

it("locks submitted practice writing until its response arrives", async () => {
  const { fake } = setup();
  await userEvent.type(await screen.findByLabelText("Question or task"), "A practice question");
  const answer = screen.getByLabelText("Your answer"); await userEvent.type(answer, "My submitted answer");
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "POST" && String(path).endsWith("/attempts") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Save attempt" }));
  expect(answer.matches(":disabled")).toBe(true);
  finish!(Response.json({ code: "invalid", message: "Attempt refused." }, { status: 422 }));
  await screen.findByText(/Attempt refused/);
  expect((answer as HTMLTextAreaElement).value).toBe("My submitted answer");
});

it("recovers an improved answer after leaving practice", async () => {
  renderApp("/", {}, (fake) => {
    const workspace = fake.addWorkspace("Practice recovery");
    fake.learning.addAttempt(workspace.id, { prompt: "My earlier question", answer: "My original answer" });
    return `/workspaces/${workspace.id}/practice`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Improve this answer" }));
  const field = screen.getByLabelText("Your improved answer"); await userEvent.clear(field); await userEvent.type(field, "My revised explanation in progress");
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Practice recovery/ }));
  await userEvent.click((await screen.findAllByRole("link", { name: "Practice" })).find(link => link.getAttribute("href") !== "/learn")!);
  expect((await screen.findByLabelText("Your improved answer") as HTMLTextAreaElement).value).toBe("My revised explanation in progress");
});
