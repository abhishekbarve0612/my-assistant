// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function open() {
  return renderApp("/", {}, (fake) => {
    const workspace = fake.addWorkspace("Distributed systems");
    fake.folders.push({ id: "f1", path: "/Users/a/notes/web", kind: "web_notes", scan_interval_s: 300, workspace_ids: null, last_scan_at: "2026-10-22T04:00:00Z", status: "ok", last_report: { added: 12, changed: 1, removed: 0, skipped: [{ path: "History/old.html", reason: "history" }] } });
    fake.sources.push({ id: "s1", workspace_id: workspace.id, kind: "html", name: "raft.html", folder_id: "f1", origin: { path: "raft.html" }, revision: "sr1", updated_at: "2026-10-22T04:00:00Z" });
    fake.sources.push({ id: "s2", workspace_id: workspace.id, kind: "pdf", name: "paxos.pdf", folder_id: null, origin: { filename: "paxos.pdf" }, revision: "sr2", updated_at: "2026-10-22T04:00:00Z" });
    return `/workspaces/${workspace.id}/material`;
  });
}

const sources = () => screen.findByRole("region", { name: "Sources" });

describe("sources", () => {
  it("lists folder files and uploads; only uploads can be removed here", async () => {
    const user = userEvent.setup();
    const { fake } = open();
    const region = await sources();
    const folderItem = (await within(region).findByText("raft.html")).closest("li")!;
    const uploadItem = within(region).getByText("paxos.pdf").closest("li")!;
    expect(folderItem.textContent).toContain("From /Users/a/notes/web");
    expect(within(folderItem as HTMLElement).queryByRole("button", { name: /Remove/ })).toBeNull();
    await user.click(within(uploadItem as HTMLElement).getByRole("button", { name: "Remove paxos.pdf" }));
    await user.click(within(screen.getByRole("dialog", { name: "Remove paxos.pdf?" })).getByRole("button", { name: "Remove source" }));
    await waitFor(() => expect(fake.sources.map((s) => s.id)).toEqual(["s1"]));
    expect(within(region).getByText(/12 added/)).toBeTruthy();
    expect(within(region).getByText(/1 skipped/)).toBeTruthy();
  });

  it("adds pasted text as a source", async () => {
    const user = userEvent.setup();
    const { fake } = open();
    const region = await sources();
    await user.click(await within(region).findByText("Add material"));
    await user.type(within(region).getByLabelText("Paste text"), "Paxos has two phases.");
    await user.type(within(region).getByLabelText("Name"), "Paxos summary");
    await user.click(within(region).getByRole("button", { name: "Add text" }));
    expect(await within(region).findByText("Paxos summary")).toBeTruthy();
    expect(fake.sources.at(-1)).toMatchObject({ name: "Paxos summary", kind: "text" });
  });

  it("refuses an oversized upload before sending it", async () => {
    const user = userEvent.setup();
    const { fake } = open();
    const region = await sources();
    await user.click(await within(region).findByText("Add material"));
    const big = new File([new Uint8Array(10 * 1024 * 1024 + 1)], "huge.pdf", { type: "application/pdf" });
    await user.upload(within(region).getByLabelText("Upload a file"), big);
    expect((await within(region).findByRole("alert")).textContent).toMatch(/10 MB/);
    expect(fake.requests("POST", "/workspaces/")).toHaveLength(0);
  });
});

it("opens extracted source text and keeps Add material folded initially", async () => {
  const user = userEvent.setup();
  const { fake } = open();
  fake.locations.push({ kind: "source", source_id: "s2", revision: "sr2", location_id: "page-1", title: "paxos.pdf", heading: "Page 1", text: "Paxos has two phases.", page: 1, current: true, href: "/sources/s2/locations/page-1" });
  const region = await sources();
  const details = (await within(region).findByText("Add material")).closest("details")!;
  expect(details.open).toBe(false);
  await user.click(await within(region).findByRole("button", { name: "Read paxos.pdf" }));
  expect(await screen.findByText("Paxos has two phases.")).toBeTruthy();
});
