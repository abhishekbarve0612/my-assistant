// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer, markOf } from "../../../api/fake";
import { getNote } from "../../../api/client";
import type { NoteReview } from "../../../api/contracts";
import { navigate } from "../../../router";
import { ReviewPanel } from "../ReviewPanel";
import { DebriefEvidence } from "../../debrief/DebriefEvidence";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });
async function setup(query: string) {
  const fake = new FakeServer(); const w = fake.addWorkspace("Algorithms"); const node = fake.addNote(w.id, "my_note", "HashMap notes", "Resize doubles capacity.");
  vi.stubGlobal("fetch", fake.fetch); const note = await getNote(node.id);
  const old: NoteReview = { id: "older-review", note_id: note.id, note_revision: "older-revision", marks: [{ ...markOf("good", 0, 6, "Cited older feedback"), id: "cited-mark", disputed: false, quote: "Resize", stale: false }], polished: null, rubric: "Stored rubric", format: "markdown", summary: "Older saved review", state: "ready", attempt_id: null, accepted_revision: null, current_note_revision: note.revision, against: [], created_at: fake.now() };
  const latest: NoteReview = { ...old, id: "latest-review", note_revision: note.revision, summary: "Latest saved review", marks: [{ ...markOf("good", 0, 6, "Unrelated latest feedback"), id: "latest-mark", disputed: false, quote: "Resize", stale: false }] };
  fake.reviews.push(old, latest);
  window.history.replaceState(null, "", `/library/notes/${note.id}${query}`);
  Element.prototype.scrollIntoView = vi.fn();
  return { fake, note, old, latest };
}

it("opens an older cited review and focuses its exact mark without requesting a review", async () => {
  const { fake, note } = await setup("?review=older-review&mark=cited-mark");
  render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText("Cited older feedback");
  const cited = screen.getByRole("listitem", { name: "Cited review mark" });
  expect(document.activeElement).toBe(cited);
  expect(screen.queryByText("Latest saved review")).toBeNull();
  expect(fake.requests("POST", `/notes/${note.id}/reviews`)).toHaveLength(0);
});

it.each(["?review=missing", "?review=", "?mark=cited-mark"])("doesn't substitute the latest review for invalid citation %s", async (query) => {
  const { fake, note } = await setup(query); render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText(/cited review isn't available|link doesn't identify a saved review/);
  expect(screen.queryByText("Latest saved review")).toBeNull();
  expect(fake.requests("POST", `/notes/${note.id}/reviews`)).toHaveLength(0);
});

it("keeps a missing mark explicit within the correct saved review", async () => {
  const { note } = await setup("?review=older-review&mark=missing"); render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText(/cited mark isn't available/);
  expect(screen.getByText("Older saved review")).toBeTruthy();
  expect(screen.queryByRole("listitem", { name: "Cited review mark" })).toBeNull();
});

it("updates the saved-review URL and drops the previous mark when selecting another review", async () => {
  const { note } = await setup("?review=older-review&mark=cited-mark"); render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText("Cited older feedback");
  await userEvent.selectOptions(screen.getByLabelText("Saved reviews"), "latest-review");
  await screen.findByText("Latest saved review");
  expect(new URLSearchParams(window.location.search).get("review")).toBe("latest-review");
  expect(new URLSearchParams(window.location.search).has("mark")).toBe(false);
});

it("ignores an old review read after navigating to another citation", async () => {
  const { fake, note, old } = await setup("?review=older-review&mark=cited-mark");
  let release: ((r: Response) => void) | undefined;
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => String(url).endsWith("/reviews/older-review") ? new Promise<Response>((resolve) => { release = resolve; }) : fake.fetch(url, init));
  render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await waitFor(() => expect(release).toBeTypeOf("function"));
  await act(async () => { navigate(`/library/notes/${note.id}?review=latest-review`); });
  await screen.findByText("Latest saved review");
  await act(async () => { release!(Response.json(old)); });
  expect(screen.queryByText("Cited older feedback")).toBeNull();
});

it("builds an exact note-review-mark link from evidence metadata", async () => {
  const { fake, note } = await setup("");
  fake.debrief.evidence.push({ ref: { kind: "review_mark", id: "cited-mark" }, at: fake.now(), day: "2026-10-24", workspace_id: note.workspace_id, source: "note_review", topic: "HashMap", topic_key: "hashmap", polarity: "strength", categories: [], item: "n:older-review", label: "Your note", quote: "Resize", note: "Stored feedback", note_id: note.id, review_id: "older-review" });
  render(<DebriefEvidence refs={[{ kind: "review_mark", id: "cited-mark" }]} text="A cited strength" onClose={() => {}} />);
  const link = await screen.findByRole("link", { name: "Open cited note review" });
  expect(link.getAttribute("href")).toBe(`/library/notes/${note.id}?review=older-review&mark=cited-mark`);
});

it("makes an explicitly requested new review visible after opening an old citation", async () => {
  const { fake, note } = await setup("?review=older-review&mark=cited-mark");
  fake.nextReview = { marks: [markOf("good", 0, 6, "Newly requested feedback")], polished: null };
  render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText("Cited older feedback");
  await userEvent.click(screen.getByRole("button", { name: "Request a new review" }));
  await screen.findByText("Newly requested feedback", { selector: "p" });
  expect(new URLSearchParams(window.location.search).get("review")).not.toBe("older-review");
  expect(new URLSearchParams(window.location.search).has("mark")).toBe(false);
  expect(fake.requests("POST", `/notes/${note.id}/reviews`)).toHaveLength(1);
});

it("opens the saved review and mark through the complete library route", async () => {
  const { old } = await setup("");
  const { fake } = renderApp("/today", {}, (f) => {
    const w = f.addWorkspace("Algorithms"); const node = f.addNote(w.id, "my_note", "HashMap notes", "Resize doubles capacity.");
    f.reviews.push({ ...old, note_id: node.id }, { ...old, id: "latest", note_id: node.id, summary: "Another later review" });
    return `/library/notes/${node.id}?review=older-review&mark=cited-mark`;
  });
  await screen.findByText("Cited older feedback");
  expect(document.activeElement).toBe(screen.getByRole("listitem", { name: "Cited review mark" }));
  expect(screen.queryByText("Another later review")).toBeNull();
  expect(fake.requests("POST", "/notes/").filter((r) => r.path.endsWith("/reviews"))).toHaveLength(0);
});

it("refuses a review belonging to a different note", async () => {
  const { fake } = await setup("?review=older-review&mark=cited-mark");
  const other = fake.addNote(fake.workspaces[0].id, "my_note", "Other note", "Other text"); const note = await getNote(other.id);
  render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText(/cited review isn't available for this note/);
  expect(screen.queryByText("Cited older feedback")).toBeNull();
});

it("retains the old-server fallback when note metadata is absent", async () => {
  const { fake, note } = await setup("");
  fake.debrief.evidence.push({ ref: { kind: "review_mark", id: "cited-mark" }, at: fake.now(), day: "2026-10-24", workspace_id: note.workspace_id, source: "note_review", topic: "HashMap", topic_key: "hashmap", polarity: "strength", categories: [], item: "n:older-review", label: "Your note", quote: "Resize", note: "Stored feedback" });
  render(<DebriefEvidence refs={[{ kind: "review_mark", id: "cited-mark" }]} text="A cited strength" onClose={() => {}} />);
  await screen.findByText(/Opening the original note needs its note ID/);
  expect(screen.queryByRole("link", { name: "Open cited note review" })).toBeNull();
});

it("lets the owner choose the sole saved review when a citation is unavailable", async () => {
  const { fake, note, latest } = await setup("?review=missing&mark=old-mark");
  fake.reviews = [latest]; render(<ReviewPanel note={note} onAccepted={() => {}} />);
  await screen.findByText(/cited review isn't available/);
  await userEvent.selectOptions(screen.getByLabelText("Saved reviews"), "latest-review");
  await screen.findByText("Latest saved review");
  expect(new URLSearchParams(window.location.search).has("mark")).toBe(false);
});

it("ignores a stale acceptance callback after citation navigation", async () => {
  const { fake, note, old } = await setup("?review=older-review");
  old.note_revision = note.revision; old.polished = "Updated explanation.";
  let release: (() => void) | undefined;
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (String(url).endsWith("/reviews/older-review/accept")) await new Promise<void>((resolve) => { release = resolve; });
    return fake.fetch(url, init);
  });
  const accepted = vi.fn(); render(<ReviewPanel note={note} onAccepted={accepted} />);
  await userEvent.click(await screen.findByRole("button", { name: "Accept polished version" }));
  await act(async () => { navigate(`/library/notes/${note.id}?review=latest-review`); });
  await screen.findByText("Latest saved review");
  await act(async () => { release?.(); });
  expect(accepted).not.toHaveBeenCalled();
  expect(screen.getByText("Latest saved review")).toBeTruthy();
});
