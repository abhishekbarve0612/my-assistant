// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
it("recovers a private reflection after navigation without posting it", async () => {
  const { fake } = renderApp("/me");
  await userEvent.type(await screen.findByLabelText("What's on your mind?"), "Keep this private unfinished thought.");
  await userEvent.type(screen.getByLabelText("One next step (optional)"), "Rest this evening");
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  expect((await screen.findByLabelText("What's on your mind?") as HTMLTextAreaElement).value).toBe("Keep this private unfinished thought.");
  expect((screen.getByLabelText("One next step (optional)") as HTMLInputElement).value).toBe("Rest this evening");
  expect(fake.requests("POST", "/reflections")).toHaveLength(0);
});

it("shows a retryable reflection-history error without blocking writing", async () => {
  const { fake } = renderApp("/me", {}, (f) => f.failNext("GET /reflections", { message: "History unavailable." }));
  await userEvent.type(await screen.findByLabelText("What's on your mind?"), "My current thought");
  await userEvent.click(await screen.findByRole("button", { name: "Retry reflection history" }));
  await waitFor(() => expect(fake.requests("GET", "/reflections")).toHaveLength(2));
  expect(screen.queryByText("History unavailable.")).toBeNull();
  expect((screen.getByLabelText("What's on your mind?") as HTMLTextAreaElement).value).toBe("My current thought");
});

it("locks submitted reflection text and retains it after a refusal", async () => {
  const { fake } = renderApp("/me");
  const input = await screen.findByLabelText("What's on your mind?"); await userEvent.type(input, "Submitted words");
  const base = fake.fetch; let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "POST" && String(path).endsWith("/reflections") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Keep this" }));
  expect(input.matches(":disabled")).toBe(true);
  finish!(Response.json({ code: "invalid", message: "Reflection refused." }, { status: 422 }));
  expect(await screen.findByText(/Reflection refused/)).toBeTruthy();
  expect((input as HTMLTextAreaElement).value).toBe("Submitted words");
});

it("retains a reflection's request identity across a refused save and navigation", async () => {
  const { fake } = renderApp("/me");
  await userEvent.type(await screen.findByLabelText("What's on your mind?"), "A reflection to retry");
  fake.failNext("POST /reflections", { status: 422, message: "Refused for now." });
  await userEvent.click(screen.getByRole("button", { name: "Keep this" }));
  await screen.findByText(/Refused for now/);
  const first = fake.requests("POST", "/reflections")[0].body?.request_id;
  await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  await screen.findByLabelText("What's on your mind?");
  await userEvent.click(screen.getByRole("button", { name: "Keep this" }));
  await screen.findByText("Reflection saved.");
  expect(fake.requests("POST", "/reflections")[1].body?.request_id).toBe(first);
});
