// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
function setup() {
  return renderApp("/", {}, (fake) => {
    const workspace = fake.addWorkspace("Material recovery");
    return `/workspaces/${workspace.id}/material`;
  });
}
async function openPaste() {
  const summary = await screen.findByText("Add material", { selector: "summary" });
  if (!summary.closest("details")?.open) await userEvent.click(summary);
  return screen.getByLabelText("Paste text");
}

it("recovers pasted material after leaving the workspace", async () => {
  setup();
  await userEvent.type(await openPaste(), "Keep this unfinished source.");
  await userEvent.type(screen.getByLabelText("Name"), "My working source");
  await userEvent.click(within(screen.getByRole("navigation", { name: "Primary" })).getByRole("link", { name: "Settings" }));
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  await userEvent.click(screen.getByRole("link", { name: "Study" }));
  await userEvent.click(await screen.findByRole("link", { name: /^Material recovery/ }));
  await userEvent.click(await screen.findByRole("link", { name: "Material" }));
  expect((await openPaste() as HTMLTextAreaElement).value).toBe("Keep this unfinished source.");
  expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("My working source");
});

it("preserves failed pasted material and reuses its request identity on explicit retry", async () => {
  const { fake } = setup();
  await userEvent.type(await openPaste(), "A retried source.");
  fake.failNext("POST /workspaces/w1/sources", { network: true });
  await userEvent.click(screen.getByRole("button", { name: "Add text" }));
  expect(await screen.findByText("Can't reach the assistant server.")).toBeTruthy();
  const old = fake.requests("POST", "/workspaces/w1/sources")[0];
  await userEvent.click(screen.getByRole("button", { name: "Add text" }));
  await waitFor(() => expect(fake.requests("POST", "/workspaces/w1/sources")).toHaveLength(2));
  expect(fake.requests("POST", "/workspaces/w1/sources")[1].body?.request_id).toBe(old.body?.request_id);
});

it("locks pasted fields during upload and distinguishes saved material from a failed list refresh", async () => {
  const { fake } = setup();
  const input = await openPaste(); await userEvent.type(input, "Persisted even if refresh fails.");
  const base = fake.fetch; let finish: (() => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "POST" && String(path).endsWith("/sources")
    ? new Promise<Response>((resolve) => { finish = () => { void base(path, init).then(resolve); }; }) : base(path, init));
  await userEvent.click(screen.getByRole("button", { name: "Add text" }));
  expect(input.matches(":disabled")).toBe(true);
  fake.failNext("GET /workspaces/w1/sources", { message: "Source list offline." });
  finish!();
  expect(await screen.findByText(/Material was saved, but the source list could not be refreshed/)).toBeTruthy();
  expect((input as HTMLTextAreaElement).value).toBe("");
  expect(fake.sources).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Refresh sources" }));
  await waitFor(() => expect(screen.queryByText(/Material was saved, but the source list could not be refreshed/)).toBeNull());
  expect(fake.requests("POST", "/workspaces/w1/sources")).toHaveLength(1);
});

it("offers partial recovery when source folders cannot be read", async () => {
  const { fake } = renderApp("/", {}, (fake) => {
    const w = fake.addWorkspace("Material recovery");
    fake.failNext("GET /source-folders", { message: "Folder status offline." });
    return `/workspaces/${w.id}/material`;
  });
  expect(await screen.findByText(/Sources are available, but folder status could not be loaded/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Retry folder status" }));
  await waitFor(() => expect(screen.queryByText(/Sources are available, but folder status could not be loaded/)).toBeNull());
  expect(fake.requests("GET", "/workspaces/w1/sources")).toHaveLength(1);
});

it("keeps a failed file available for explicit retry with the same request identity", async () => {
  const { fake } = setup();
  await openPaste();
  fake.failNext("POST /workspaces/w1/sources", { network: true });
  await userEvent.upload(screen.getByLabelText("Upload a file"), new File(["Material from a file."], "retry.txt", { type: "text/plain" }));
  const retry = await screen.findByRole("button", { name: "Retry file upload" });
  const first = fake.requests("POST", "/workspaces/w1/sources")[0].body?.request_id;
  await userEvent.click(retry);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Retry file upload" })).toBeNull());
  expect(fake.requests("POST", "/workspaces/w1/sources")[1].body?.request_id).toBe(first);
  expect(fake.sources).toHaveLength(1);
});

it("confirms removing an upload without claiming to delete retained citations", async () => {
  const { fake } = renderApp("/", {}, (fake) => {
    const w = fake.addWorkspace("Material recovery");
    fake.sources.push({ id: "upload-1", workspace_id: w.id, kind: "text", name: "My source", folder_id: null, origin: {}, revision: "v1", updated_at: "2026-10-23T00:00:00Z" });
    return `/workspaces/${w.id}/material`;
  });
  await userEvent.click(await screen.findByRole("button", { name: "Remove My source" }));
  const dialog = screen.getByRole("dialog", { name: "Remove My source?" });
  expect(within(dialog).getByText(/Existing citations keep their stored versions/)).toBeTruthy();
  expect(fake.requests("DELETE", "/sources/")).toHaveLength(0);
  await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(fake.sources).toHaveLength(1);
});
