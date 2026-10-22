// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { markOf, type FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const TEXT = "Raft picks the oldest node as leader. Followers vote once per term. Logs flow from the leader. Then entries commit.";
const span = (part: string) => [TEXT.indexOf(part), TEXT.indexOf(part) + part.length] as const;

function seed(fake: FakeServer) {
  const workspace = fake.addWorkspace("Distributed systems");
  const source = { id: "s1", workspace_id: workspace.id, kind: "html" as const, name: "Raft paper", folder_id: null, origin: {}, revision: "sr1", updated_at: "2026-10-22T04:00:00Z" };
  fake.sources.push(source);
  fake.locations.push({ kind: "source", source_id: "s1", title: "Raft paper", revision: "sr1", location_id: "sec-5-2", heading: "5.2 Leader election", text: "Randomized election timeouts ensure that split votes are rare.", page: 4, current: false, href: "/sources/s1/locations/sec-5-2" });
  const note = fake.addNote(workspace.id, "my_note", "My Raft notes", TEXT);
  fake.nextReview = {
    marks: [
      markOf("mistake", ...span("picks the oldest node as leader"), "Raft elects whichever candidate first wins a majority.", { suggestion: "elects a leader by majority vote" }),
      markOf("good", ...span("Followers vote once per term."), "Right: one vote per term.", { source_ref: { kind: "source_location", id: "gone", location_id: "x", status: "unavailable" } }),
      markOf("clarity", ...span("Logs flow from the leader."), "Say which way: the leader appends entries to followers.", { suggestion: "The leader replicates its log to followers." }),
      // Stored mark references were checked when the review was made, so they carry no status.
      markOf("missed", ...span("Then entries commit."), "You left out randomised election timeouts.", { source_ref: { kind: "source_location", id: "s1", revision: "sr1", location_id: "sec-5-2", label: "Raft paper, 5.2" } }),
    ],
    polished: "Raft elects a leader by majority vote. Followers vote once per term, and randomised timeouts make split votes rare. The leader replicates its log to followers.",
  };
  return note;
}

async function reviewed() {
  const user = userEvent.setup();
  let noteId = "";
  const rendered = renderApp("/", {}, (fake) => { noteId = seed(fake).id; return `/library/notes/${noteId}`; });
  await user.click(await screen.findByRole("button", { name: "Request review" }));
  await screen.findByRole("region", { name: "Review" });
  return { user, noteId, ...rendered };
}

describe("note review", () => {
  it("anchors each mark to its span, with a label that doesn't rely on colour", async () => {
    await reviewed();
    const marks = Array.from(document.querySelectorAll("mark"));
    expect(marks.map((m) => [m.dataset.kind, m.querySelector(".mark-text")?.textContent ?? ""])).toEqual([
      ["mistake", "picks the oldest node as leader"],
      ["good", "Followers vote once per term."],
      ["clarity", "Logs flow from the leader."],
      ["missed", "Then entries commit."],
    ]);
    const mistake = marks.find((m) => m.dataset.kind === "mistake")!;
    const description = document.getElementById(mistake.getAttribute("aria-describedby")!.split(" ")[0])!;
    expect(description.textContent).toContain("Mistake");
    expect(description.textContent).toContain("Raft elects whichever candidate first wins a majority.");
    expect(mistake.getAttribute("tabindex")).toBe("0");
    const list = screen.getByRole("list", { name: "Marks" });
    for (const label of ["Mistake", "Missed point", "Clearer wording", "Good"]) expect(within(list).getAllByText(label).length).toBeGreaterThan(0);
  });

  it("never edits the owner's note: only the owner's acceptance creates a new version", async () => {
    const { fake, noteId } = await reviewed();
    expect(screen.queryByRole("button", { name: /apply|fix|replace/i })).toBeNull();
    expect(fake.nodes.find((n) => n.id === noteId)!.revisions).toHaveLength(1);
    expect(fake.nodes.find((n) => n.id === noteId)!.revisions[0].content).toBe(TEXT);
  });

  it("keeps the original as the previous version after accepting the polished one", async () => {
    const { user, fake, noteId } = await reviewed();
    await user.click(screen.getByRole("button", { name: "Accept polished version" }));
    await waitFor(() => expect(fake.nodes.find((n) => n.id === noteId)!.revisions).toHaveLength(2));
    expect(await screen.findByText(/original is kept as version 1/i)).toBeTruthy();
    const versions = screen.getByLabelText("Version") as HTMLSelectElement;
    expect(Array.from(versions.options).map((o) => o.textContent)).toEqual(["Version 2 (current)", "Version 1"]);
    expect(fake.nodes.find((n) => n.id === noteId)!.revisions[0].content).toBe(TEXT);
  });

  it("shows a disputed mark as disputed", async () => {
    const { user } = await reviewed();
    const list = screen.getByRole("list", { name: "Marks" });
    const item = within(list).getAllByRole("listitem").find((li) => li.textContent?.includes("Raft elects whichever"))!;
    await user.click(within(item).getByRole("button", { name: "Dispute" }));
    await user.type(within(item).getByLabelText("Why do you disagree?"), "The paper says the same.");
    await user.click(within(item).getByRole("button", { name: "Send dispute" }));
    expect(await within(item).findByText("Disputed")).toBeTruthy();
    expect(document.querySelector('mark[data-kind="mistake"]')?.getAttribute("data-disputed")).toBe("true");
  });

  it("opens a mark's source at the referenced revision, and explains a missing one", async () => {
    const { user, fake } = await reviewed();
    const list = screen.getByRole("list", { name: "Marks" });
    await user.click(within(list).getByRole("button", { name: /Raft paper/ }));
    const dialog = await screen.findByRole("dialog", { name: /5.2 Leader election/ });
    expect(within(dialog).getByText(/split votes are rare/)).toBeTruthy();
    expect(within(dialog).getByText(/newer version/i)).toBeTruthy();
    expect(fake.requests("GET", "/sources/s1/locations/sec-5-2").at(-1)?.path).toContain("revision=sr1");
    expect(within(list).getByText(/Reference unavailable/)).toBeTruthy();
  });
});
