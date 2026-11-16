// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
vi.mock("../../../api/notebooks", () => ({
  listNotebookStudyGuides: vi.fn(),
  estimateNotebookStudyGuide: vi.fn(),
  makeNotebookStudyGuide: vi.fn(),
  makeNotebookRecallQuestions: vi.fn(),
}));
import {
  estimateNotebookStudyGuide,
  listNotebookStudyGuides,
  makeNotebookRecallQuestions,
  makeNotebookStudyGuide,
} from "../../../api/notebooks";
import { NotebookStudy } from "../NotebookStudy";
import type { PageState } from "../../../api/notebooksTypes";

const saved = { note_revision: "rev-1" } as PageState;
const estimate = {
  characters: 1200,
  calls: 2,
  shape: "one call",
  upper_bound_usd: 0.04,
  live: true,
  models: ["model-a"],
  page_source: { source_id: "s1", revision: "r1", name: "Notebook page: Beans" },
  attached_sources: 1,
  unavailable_sources: ["Old article"],
};

afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listNotebookStudyGuides).mockResolvedValue({ items: [] });
});

describe("study from a notebook page", () => {
  it("prices the guide first and writes it only after confirmation", async () => {
    vi.mocked(estimateNotebookStudyGuide).mockResolvedValue(estimate);
    vi.mocked(makeNotebookStudyGuide).mockResolvedValue({
      job_id: "j1",
      page_id: "p1",
      note_revision: "rev-1",
      state: "queued",
      guide: null,
      created_at: "now",
    });
    const flush = vi.fn().mockResolvedValue(saved);
    render(<NotebookStudy pageId="p1" flush={flush} />);
    fireEvent.click(screen.getByRole("button", { name: "Make a study guide…" }));
    await screen.findByText(/At most about US\$0\.04/);
    expect(screen.getByText(/Not available, left out: Old article/)).toBeTruthy();
    expect(makeNotebookStudyGuide).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Write the guide" }));
    await waitFor(() => expect(makeNotebookStudyGuide).toHaveBeenCalledTimes(1));
    const [, body] = vi.mocked(makeNotebookStudyGuide).mock.calls[0];
    const [, estimateBody] = vi.mocked(estimateNotebookStudyGuide).mock.calls[0];
    expect(body.note_revision).toBe("rev-1");
    // The confirmed request reuses the estimate's identity, so a retry can't double-queue.
    expect(body.request_id).toBe(estimateBody.request_id);
  });

  it("cannot write a guide without a live model", async () => {
    vi.mocked(estimateNotebookStudyGuide).mockResolvedValue({
      ...estimate,
      live: false,
      upper_bound_usd: null,
      models: [],
    });
    render(<NotebookStudy pageId="p1" flush={vi.fn().mockResolvedValue(saved)} />);
    fireEvent.click(screen.getByRole("button", { name: "Make a study guide…" }));
    await screen.findByText(/No live model is set up/);
    expect(
      (screen.getByRole("button", { name: "Write the guide" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("asks for recall questions from the saved version", async () => {
    vi.mocked(makeNotebookRecallQuestions).mockResolvedValue({ job_id: "j", state: "queued" });
    render(<NotebookStudy pageId="p1" flush={vi.fn().mockResolvedValue(saved)} />);
    fireEvent.click(screen.getByRole("button", { name: "Make recall questions" }));
    await screen.findByText(/wait on Practice for your OK/);
    expect(vi.mocked(makeNotebookRecallQuestions).mock.calls[0][1].note_revision).toBe("rev-1");
  });

  it("links finished guides", async () => {
    vi.mocked(listNotebookStudyGuides).mockResolvedValue({
      items: [
        {
          job_id: "j1",
          page_id: "p1",
          note_revision: "rev-1",
          state: "succeeded",
          guide: { note_id: "n9", title: "Beans guide" },
          created_at: "now",
        },
      ],
    });
    render(<NotebookStudy pageId="p1" flush={vi.fn()} />);
    const link = await screen.findByRole("link", { name: "Beans guide" });
    expect(link.getAttribute("href")).toBe("/library/notes/n9");
  });
});
