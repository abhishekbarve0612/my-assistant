// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { NotesFlow } from "../NotesFlow";
import * as api from "../../../api/notesWorkspace";
import { listSources } from "../../../api/client";
import { readDraft, writeDraft } from "../../../drafts";
import { ApiError } from "../../../api/errors";

vi.mock("../../../api/client", () => ({ listSources: vi.fn(), newRequestId: () => crypto.randomUUID() }));
vi.mock("../../../api/notesWorkspace", () => ({
  prepareNotes: vi.fn(), generateArticle: vi.fn(), readNotesJob: vi.fn(), cancelNotesJob: vi.fn(),
  importNotesText: vi.fn(), importNotesUrl: vi.fn(), importNotesFile: vi.fn(),
  readImportReceipt: vi.fn(), fileDigest: vi.fn(async () => "file-sha256"),
}));

const job = { id: "plan-1", workspace_id: "w", kind: "notes_prepare", state: "queued", attempts: 0,
  result: null, error: null, created_at: "", updated_at: "" } as const;
const preparation = {
  brief: { title: "Understand hashing", summary: "Explain the mechanism and its trade-offs.",
    prerequisites: ["Hash functions"], gaps: ["The referenced slide is missing."],
    approaches: [
      { id: "explain", label: "Build understanding", reason: "Connect the main ideas", outline: ["Why", "How"] },
      { id: "practical", label: "Practical walkthrough", reason: "Learn through an example", outline: ["A running example"] },
    ], recommended_approach: "explain",
    questions: [{ id: "basics", question: "Include hash function basics?", reason: "The lecture assumes them.",
      recommendation: "Introduce them briefly", options: ["Introduce them briefly", "Skip the basics"] }],
  }, source_ids: ["s1"], source_revisions: { s1: "r1" }, sources: [{ id: "s1", title: "Hashing" }],
  research: { saved: [], failed: [], engine: null }, inspected_characters: 300,
  available_characters: 600, unread_chunks: 0, made_by: "model",
};
const source = { id: "s1", kind: "text", name: "Hashing", folder_id: null, origin: {}, revision: "r1", updated_at: "" } as const;

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.fileDigest).mockResolvedValue("file-sha256");
  vi.mocked(listSources).mockResolvedValue([source]);
  vi.mocked(api.prepareNotes).mockResolvedValue(job);
  vi.mocked(api.readNotesJob).mockResolvedValue({ ...job, state: "succeeded", result: preparation });
  vi.mocked(api.generateArticle).mockResolvedValue({ ...job, id: "article-1", kind: "make_notes" });
});
afterEach(() => { cleanup(); window.localStorage.clear(); vi.clearAllMocks(); });

async function review() {
  render(<NotesFlow workspaceId="w" />);
  await screen.findByLabelText("Hashing");
  fireEvent.click(screen.getByLabelText("Hashing"));
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await screen.findByRole("heading", { name: "Review your article" });
}

it("inspects selected material, offers optional questions, and sends the chosen approach", async () => {
  await review();
  expect(screen.getByText("The referenced slide is missing.")).toBeTruthy();
  expect(screen.getByText(/300 of 600/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText(/Practical walkthrough/));
  fireEvent.change(screen.getByLabelText("Include hash function basics?"), { target: { value: "Skip the basics" } });
  fireEvent.change(screen.getByLabelText("Additional instructions"), { target: { value: "Keep one running example" } });
  fireEvent.click(screen.getByRole("button", { name: "Generate article" }));
  await waitFor(() => expect(api.generateArticle).toHaveBeenCalledTimes(1));
  expect(vi.mocked(api.generateArticle).mock.calls[0][1]).toMatchObject({
    preparation_id: "plan-1", approach_id: "practical", answers: { basics: "Skip the basics" },
    instructions: "Keep one running example",
  });
});

it("allows recommended defaults without answering the optional questions", async () => {
  await review();
  fireEvent.click(screen.getByRole("button", { name: "Generate article" }));
  await waitFor(() => expect(api.generateArticle).toHaveBeenCalledTimes(1));
  expect(vi.mocked(api.generateArticle).mock.calls[0][1]).toMatchObject({ approach_id: "explain", answers: {} });
});

it("supports topic-only research through an explicit preparation action", async () => {
  render(<NotesFlow workspaceId="topic" />);
  fireEvent.change(screen.getByLabelText("What would you like to understand?"), { target: { value: "Database indexes" } });
  fireEvent.click(screen.getByLabelText("Include web research"));
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await waitFor(() => expect(api.prepareNotes).toHaveBeenCalledTimes(1));
  expect(vi.mocked(api.prepareNotes).mock.calls[0][1]).toEqual({ source_ids: [], prompt: "Database indexes", research: true });
});

it("retains and explicitly reconciles the original command after a lost response and refresh", async () => {
  vi.mocked(api.prepareNotes).mockRejectedValueOnce(new Error("Connection lost"));
  const first = render(<NotesFlow workspaceId="recovery" />);
  await screen.findByLabelText("Hashing");
  fireEvent.click(screen.getByLabelText("Hashing"));
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await screen.findByText("Connection lost");
  first.unmount();
  render(<NotesFlow workspaceId="recovery" />);
  expect(api.prepareNotes).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Check original request" }));
  await screen.findByRole("heading", { name: "Review your article" });
  const calls = vi.mocked(api.prepareNotes).mock.calls;
  expect(calls[0].slice(0, 3)).toEqual(calls[1].slice(0, 3));
});

it("confirms an accepted upload by receipt after refresh without uploading again", async () => {
  vi.mocked(api.importNotesFile).mockRejectedValueOnce(new Error("Upload connection lost"));
  const first = render(<NotesFlow workspaceId="upload" />);
  fireEvent.change(screen.getByLabelText("Upload a file"), { target: { files: [new File(["lecture"], "lecture.txt")] } });
  await screen.findByText("Upload connection lost");
  first.unmount();
  vi.mocked(api.readImportReceipt).mockResolvedValue({ source_id: "s1", revision: "r1", changed: true, chunks: 1 });
  render(<NotesFlow workspaceId="upload" />);
  fireEvent.click(screen.getByRole("button", { name: "Check import result" }));
  await screen.findByText("Material added. It is selected for this article.");
  expect(api.importNotesFile).toHaveBeenCalledTimes(1);
});

it("does not let an older tab replace a newer sealed request", async () => {
  render(<NotesFlow workspaceId="tabs" />);
  await screen.findByLabelText("Hashing");
  fireEvent.click(screen.getByLabelText("Hashing"));
  const key = "notes-flow:tabs";
  const original = readDraft(key, (v): v is Record<string, unknown> => !!v && typeof v === "object")!;
  writeDraft(key, { ...original, pending: { kind: "prepare", requestId: "other-tab", input: { source_ids: ["s1"], prompt: "Other", research: false } } });
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await screen.findByText(/Another tab updated this article request/);
  expect(api.prepareNotes).not.toHaveBeenCalled();
});

it("cancels a running preparation without generating", async () => {
  vi.mocked(api.readNotesJob).mockResolvedValue(job);
  vi.mocked(api.cancelNotesJob).mockResolvedValue({ ...job, state: "cancelled" });
  render(<NotesFlow workspaceId="cancel" />);
  await screen.findByLabelText("Hashing");
  fireEvent.click(screen.getByLabelText("Hashing"));
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await screen.findByRole("button", { name: "Cancel preparation" });
  fireEvent.click(screen.getByRole("button", { name: "Cancel preparation" }));
  await screen.findByText(/Preparation cancelled/);
  expect(api.generateArticle).not.toHaveBeenCalled();
});

it("confirms a lost URL import by reading its receipt without fetching the page again", async () => {
  vi.mocked(api.importNotesUrl).mockRejectedValueOnce(new Error("URL response lost"));
  vi.mocked(api.readImportReceipt).mockResolvedValue({ source_id: "s1", revision: "r1", changed: true, chunks: 1 });
  render(<NotesFlow workspaceId="url-recovery" />);
  fireEvent.change(screen.getByLabelText("Public article URL"), { target: { value: "https://example.org/article" } });
  fireEvent.click(screen.getByRole("button", { name: "Add URL" }));
  await screen.findByText("URL response lost");
  fireEvent.click(screen.getByRole("button", { name: "Check import result" }));
  await screen.findByText("Material added. It is selected for this article.");
  expect(api.importNotesUrl).toHaveBeenCalledTimes(1);
});

it("gives separate pasted resources distinct names rather than replacing earlier material", async () => {
  vi.mocked(api.importNotesText).mockResolvedValue({ source_id: "s1", revision: "r1", changed: true, chunks: 1 });
  render(<NotesFlow workspaceId="pasted-resources" />);
  for (const text of ["First resource", "Second resource"]) {
    fireEvent.change(screen.getByLabelText("Paste learning material"), { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name: "Add pasted text" }));
    await waitFor(() => expect((screen.getByLabelText("Paste learning material") as HTMLTextAreaElement).value).toBe(""));
  }
  const calls = vi.mocked(api.importNotesText).mock.calls;
  expect(calls).toHaveLength(2);
  expect(calls[0][2]).not.toBe(calls[1][2]);
});

it("keeps clarification answers when returning from a failed generation", async () => {
  await review();
  fireEvent.change(screen.getByLabelText("Include hash function basics?"), { target: { value: "My answer" } });
  vi.mocked(api.readNotesJob).mockImplementation(async id => id === "article-1"
    ? { ...job, id, kind: "make_notes", state: "failed", error: { code: "error", message: "Writing failed" } }
    : { ...job, state: "succeeded", result: preparation });
  fireEvent.click(screen.getByRole("button", { name: "Generate article" }));
  await screen.findByText("Writing failed");
  fireEvent.click(screen.getByRole("button", { name: "Return to approach" }));
  expect((screen.getByLabelText("Include hash function basics?") as HTMLTextAreaElement).value).toBe("My answer");
});

it.each([401, 403, 404, 429])("keeps the original command when an uncertain replay receives HTTP %s", async status => {
  vi.mocked(api.prepareNotes).mockRejectedValueOnce(new Error("Connection lost"))
    .mockRejectedValueOnce(new ApiError({ code: status === 404 ? "route_missing" : "access_limited", message: "Access unavailable" }, status))
    .mockResolvedValue(job);
  render(<NotesFlow workspaceId={`access-${status}`} />);
  await screen.findByLabelText("Hashing");
  fireEvent.click(screen.getByLabelText("Hashing"));
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await screen.findByText("Connection lost");
  fireEvent.click(screen.getByRole("button", { name: "Check original request" }));
  await screen.findByText("Access unavailable");
  fireEvent.click(screen.getByRole("button", { name: "Check original request" }));
  await screen.findByRole("heading", { name: "Review your article" });
  const calls = vi.mocked(api.prepareNotes).mock.calls;
  expect(calls).toHaveLength(3);
  expect(new Set(calls.map(c => c[2])).size).toBe(1);
});

it("sets aside an unconfirmed preparation explicitly and retains its receipt after refresh", async () => {
  vi.mocked(api.readNotesJob).mockResolvedValue({ ...job, state: "needs_reconciliation", error: { code: "error", message: "All pages failed" },
    result: { research: { saved: [{ source_id: "s2", name: "Retained page", url: "https://example.org/page" }], failed: [], engine: "test" } } });
  const first = render(<NotesFlow workspaceId="unconfirmed" />);
  await screen.findByLabelText("Hashing");
  fireEvent.click(screen.getByLabelText("Hashing"));
  fireEvent.click(screen.getByRole("button", { name: "Review approach" }));
  await screen.findByText("All pages failed");
  expect(screen.getByRole("link", { name: "Retained page" })).toBeTruthy();
  fireEvent.click(screen.getByText("Set this request aside"));
  fireEvent.click(screen.getByRole("button", { name: "Keep request and return to material" }));
  expect((screen.getByLabelText("Hashing") as HTMLInputElement).checked).toBe(true);
  first.unmount(); render(<NotesFlow workspaceId="unconfirmed" />);
  expect(screen.getByText("Earlier requests")).toBeTruthy();
  expect(api.prepareNotes).toHaveBeenCalledTimes(1);
  const saved = readDraft("notes-flow:unconfirmed", (v): v is Record<string, unknown> => !!v && typeof v === "object");
  expect(saved?.history).toMatchObject([{ id: "plan-1", kind: "preparation" }]);
});

it("sets aside uncertain generation while keeping the preparation and clarification answers", async () => {
  await review();
  fireEvent.change(screen.getByLabelText("Include hash function basics?"), { target: { value: "Preserve this answer" } });
  vi.mocked(api.readNotesJob).mockImplementation(async id => id === "article-1"
    ? { ...job, id, kind: "make_notes", state: "needs_reconciliation", error: { code: "error", message: "Provider timed out" } }
    : { ...job, state: "succeeded", result: preparation });
  fireEvent.click(screen.getByRole("button", { name: "Generate article" }));
  await screen.findByText("Provider timed out");
  fireEvent.click(screen.getByText("Set this request aside"));
  fireEvent.click(screen.getByRole("button", { name: "Keep request and return to approach" }));
  expect((screen.getByLabelText("Include hash function basics?") as HTMLTextAreaElement).value).toBe("Preserve this answer");
  expect(api.generateArticle).toHaveBeenCalledTimes(1);
});
