// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import recorded from "./__fixtures__/note-review-citation-contract.json";
import { getReview } from "./client";
import { listDebriefEvidence } from "./debrief";
import { paths } from "../router";
import { DebriefEvidence } from "../features/debrief/DebriefEvidence";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });
it("opens the real evidence entry's exact note, saved review and mark", async () => {
  vi.stubGlobal("fetch", async (url: RequestInfo | URL) => String(url).includes("/evidence/") ? Response.json({detail:"Not Found"},{status:404}) : Response.json(String(url).includes("/evidence?") ? recorded.evidence : recorded.review));
  const entry = (await listDebriefEvidence())[0];
  expect(entry.note_id).toBe(recorded.note.id); expect(entry.review_id).toBe(recorded.review.id);
  const review = await getReview(entry.note_id!, entry.review_id!);
  expect(review.marks.some((m) => m.id === entry.ref.id)).toBe(true);
  render(<DebriefEvidence refs={[entry.ref]} text="Stored evidence" onClose={() => {}} />);
  const link = await screen.findByRole("link", { name: "Open cited note review" });
  expect(link.getAttribute("href")).toBe(paths.noteReview(recorded.note.id, recorded.review.id, entry.ref.id));
});
it("preserves the actual server's refusal for a mismatched note and review", async () => {
  vi.stubGlobal("fetch", async () => Response.json(recorded.mismatched_note.body, { status: recorded.mismatched_note.status }));
  await expect(getReview("other-note", recorded.review.id)).rejects.toMatchObject({ status: 404, code: "not_found" });
});
