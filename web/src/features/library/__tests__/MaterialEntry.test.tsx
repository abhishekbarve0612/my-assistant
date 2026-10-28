// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("reveals the existing material form with focus without submitting material", async () => {
  const { fake } = renderApp("/", {}, fake => `/workspaces/${fake.addWorkspace("Systems").id}/material`);
  const add = await screen.findByRole("button", { name: "Add material" });
  await userEvent.click(add);
  await waitFor(() => expect(document.activeElement?.closest(".source-add")).toBeTruthy());
  expect(screen.getByLabelText("Upload a file")).toBeTruthy();
  expect(fake.requests("POST", "/sources")).toHaveLength(0);
  const paste = screen.getByLabelText("Paste text");
  await userEvent.type(paste, "Keep this material draft");
  await userEvent.click(screen.getByRole("button", { name: "New note" }));
  const note = await screen.findByLabelText("Your note");
  await userEvent.type(note, "Keep this note draft too");
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await userEvent.click(await screen.findByRole("button", { name: "Resume draft" }));
  expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("Keep this note draft too");
  expect(screen.getByLabelText("Paste text")).toBe(paste);
  expect((paste as HTMLTextAreaElement).value).toBe("Keep this material draft");
});

it("does not describe an unread source collection as an empty workspace", async () => {
  renderApp("/", {}, fake => {
    const workspace = fake.addWorkspace("Systems");
    fake.failNext(`GET /workspaces/${workspace.id}/sources`, { status: 503 });
    return `/workspaces/${workspace.id}/material`;
  });
  await screen.findByRole("button", { name: "Retry source list" });
  expect(screen.queryByRole("heading", { name: "Start with material or a note" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Retry source list" }));
  expect(await screen.findByRole("heading", { name: "Start with material or a note" })).toBeTruthy();
});

it("keeps global Library note-centered and links to its workspace Material", async () => {
  renderApp("/library", {}, fake => { fake.addWorkspace("Systems"); });
  expect(await screen.findByRole("link", { name: "Add material in this workspace" })).toHaveProperty("href", expect.stringContaining("/workspaces/w1/material"));
  expect(screen.getAllByRole("button", { name: "New note" })).toHaveLength(1);
  expect(screen.queryByLabelText("Upload a file")).toBeNull();
});
