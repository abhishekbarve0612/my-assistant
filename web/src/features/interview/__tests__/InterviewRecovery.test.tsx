// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
async function setup() {
  const app = renderApp("/interview", {}, (fake) => { fake.addWorkspace("Interviews"); fake.interview.addQuestion("Explain a queue", "dsa"); fake.interview.addQuestion("Explain a stack", "dsa"); });
  await userEvent.click(await screen.findByRole("button", { name: "Start interview" }));
  await screen.findByRole("timer");
  return app;
}

it("keeps the answer draft while paused and restores it on resume", async () => {
  const { fake } = await setup();
  await userEvent.type(await screen.findByLabelText("Message"), "My unfinished interview answer");
  await userEvent.click(screen.getByRole("button", { name: "Pause" }));
  await screen.findByRole("button", { name: "Resume" });
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Resume" }));
  expect((await screen.findByLabelText("Message") as HTMLTextAreaElement).value).toBe("My unfinished interview answer");
  expect(fake.requests("POST", "/threads/")).toHaveLength(0);
});

it("locks other interview actions while one is pending", async () => {
  const { fake } = await setup();
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "POST" && String(path).endsWith("/hint") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Ask for a hint" }));
  expect((screen.getByRole("button", { name: "Pause" }) as HTMLButtonElement).disabled).toBe(true);
  finish!(Response.json({ code: "invalid", message: "Hint refused." }, { status: 422 }));
  await screen.findByText("Hint refused.");
});

it("reports a failed server-clock recheck while retaining the interview", async () => {
  const { fake } = await setup();
  const id = fake.interview.sessions[0].id;
  fake.failNext(`GET /interview/sessions/${id}`, { message: "Interview recheck unavailable." });
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  try {
    document.dispatchEvent(new Event("visibilitychange"));
    await userEvent.click(await screen.findByRole("button", { name: "Retry interview" }));
    await waitFor(() => expect(screen.queryByText("Interview recheck unavailable.")).toBeNull());
    expect(screen.getByRole("timer")).toBeTruthy();
  } finally { visibility.mockRestore(); }
});
