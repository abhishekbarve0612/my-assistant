// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FakeServer, markOf } from "../../../api/fake";
import { ReviewPanel } from "../ReviewPanel";
import { MaterialRefLink } from "../../sources/MaterialRefLink";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });

it("restores a completed disputed review after remount without requesting another review", async () => {
  const fake = new FakeServer();
  vi.stubGlobal("fetch", fake.fetch);
  const workspace = fake.addWorkspace("Systems");
  const node = fake.addNote(workspace.id, "my_note", "Threads", "Threads share memory.");
  fake.nextReview = { marks: [markOf("mistake", 0, 7, "Check this.", { disputed: true })], polished: "Shared memory." };
  const { getNote } = await import("../../../api/client");
  const note = await getNote(node.id);
  const user = userEvent.setup();
  const first = render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await user.click(await screen.findByRole("button", { name: "Request review" }));
  await user.click(await screen.findByRole("button", { name: "Dispute" }));
  await user.type(screen.getByLabelText("Why do you disagree?"), "I disagree.");
  await user.click(screen.getByRole("button", { name: "Send dispute" }));
  await screen.findByText("Disputed");
  first.unmount();
  render(<ReviewPanel note={note} onAccepted={() => {}} />);
  expect(await screen.findByText("Disputed")).toBeTruthy();
  expect(fake.requests("POST", `/notes/${note.id}/reviews`)).toHaveLength(1);
});

it("opens a real backend my_note citation kind", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ kind: "my_note", source_id: "note-1", revision: "r1", location_id: "intro", heading: "Intro", text: "Stored quotation.", title: "My notes", page: null, current: true, href: "/library/notes/note-1#intro" })));
  render(<MaterialRefLink value={{ kind: "source_location", id: "note-1", location_id: "intro", revision: "r1", label: "My notes" }} />);
  await userEvent.setup().click(screen.getByRole("button", { name: "My notes" }));
  await waitFor(() => expect(screen.getByRole("link", { name: "Open the note" }).getAttribute("href")).toBe("/library/notes/note-1?revision=r1"));
});

it("recovers a queued job and stops reconnecting after three failures until Retry", async () => {
  const fake = new FakeServer();
  const workspace = fake.addWorkspace("Recovery");
  const node = fake.addNote(workspace.id, "my_note", "Memory", "Stored text.");
  vi.stubGlobal("fetch", fake.fetch);
  const { getNote } = await import("../../../api/client");
  const note = await getNote(node.id);
  const job = { id: "pending-job", state: "queued", kind: "note_review", created_at: "2026-10-22" };
  let checks = 0;
  let posts = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    if (input.endsWith(`/notes/${node.id}/reviews`)) {
      if (init?.method === "POST") posts++;
      return Response.json({ items: [{ review_id: job.id, note_revision: note.revision, job, review: null }] });
    }
    if (input.endsWith(`/jobs/${job.id}`)) { checks++; throw new TypeError("Offline"); }
    return fake.fetch(input, init);
  }));
  render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText(/Couldn't reconnect/, {}, { timeout: 6000 });
  expect(checks).toBe(3);
  expect((screen.getByRole("button", { name: "Request review" }) as HTMLButtonElement).disabled).toBe(true);
  expect(posts).toBe(0);
  await userEvent.setup().click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(checks).toBe(4));
  expect(posts).toBe(0);
});
