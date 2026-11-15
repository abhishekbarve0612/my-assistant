// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, act, waitFor } from "@testing-library/react";
import { useNotebookDraft } from "../useNotebookDraft";
import { emptyDocument } from "../document";
vi.mock("../../../api/notebooks", () => ({
  getNotebookDraft: vi.fn().mockRejectedValue(new Error("offline")),
  checkpointNotebook: vi.fn(),
  commitNotebook: vi.fn(),
}));
import { checkpointNotebook } from "../../../api/notebooks";
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.clearAllMocks();
});
describe("notebook recovery", () => {
  it("keeps newer typing when an older checkpoint is acknowledged", async () => {
    let resolve: (
      v: import("../../../api/notebooksTypes").PageState,
    ) => void = () => {};
    vi.mocked(checkpointNotebook).mockImplementation(
      () => new Promise((r) => (resolve = r)),
    );
    const { result } = renderHook(() =>
      useNotebookDraft(
        "owner",
        "workspace",
        "00000000000000000000000000000001",
        null,
      ),
    );
    await waitFor(() => expect(result.current.ready).toBe(true));
    const first = emptyDocument();
    first.title = "first";
    act(() => result.current.update(first));
    let save: Promise<unknown>;
    act(() => {
      save = result.current.checkpoint();
    });
    const second = { ...first, title: "second" };
    act(() => result.current.update(second));
    await act(async () => {
      resolve({
        page_id: "00000000000000000000000000000001",
        workspace_id: "workspace",
        note_revision: null,
        draft_revision: 1,
        checkpoint_id: "checkpoint",
        document: first,
        document_hash: "first",
        parent_id: null,
        read_only: false,
        representation: "notebook",
      });
      await save;
    });
    expect(result.current.document.title).toBe("second");
    expect(result.current.status).toBe("On this device");
  });
});

it("does not treat newer text as saved when an old pending request is retried", async () => {
  const { result } = renderHook(() =>
    useNotebookDraft(
      "owner",
      "workspace",
      "00000000000000000000000000000002",
      null,
    ),
  );
  await waitFor(() => expect(result.current.ready).toBe(true));
  const first = emptyDocument();
  first.title = "first";
  vi.mocked(checkpointNotebook).mockRejectedValueOnce(
    new Error("lost response"),
  );
  act(() => result.current.update(first));
  await act(async () => {
    await result.current.checkpoint().catch(() => {});
  });
  act(() => result.current.update({ ...first, title: "second" }));
  vi.mocked(checkpointNotebook).mockResolvedValueOnce({
    page_id: "00000000000000000000000000000002",
    workspace_id: "workspace",
    note_revision: null,
    draft_revision: 1,
    checkpoint_id: "one",
    document: first,
    document_hash: "first",
    parent_id: null,
    read_only: false,
    representation: "notebook",
  });
  await act(async () => {
    await result.current.retry();
  });
  expect(result.current.document.title).toBe("second");
  expect(result.current.status).toBe("On this device");
});

it("keeps the latest title when an editor transaction carries an older envelope", async () => {
  const { result } = renderHook(() =>
    useNotebookDraft(
      "owner",
      "workspace",
      "00000000000000000000000000000003",
      null,
    ),
  );
  await waitFor(() => expect(result.current.ready).toBe(true));
  const old = result.current.document;
  act(() => result.current.update({ ...old, title: "Closures" }));
  act(() =>
    result.current.update(
      {
        ...old,
        content: {
          ...old.content,
          content: [
            {
              type: "paragraph",
              attrs: { block_id: "00000000000000000000000000000009" },
              content: [{ type: "text", text: "body" }],
            },
          ],
        },
      },
      true,
    ),
  );
  expect(result.current.document.title).toBe("Closures");
});
