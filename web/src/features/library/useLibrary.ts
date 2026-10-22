import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, applyLibraryOperation, getLibrary, newRequestId } from "../../api/client";
import type { LibraryNode, LibraryOperation, LibraryResult, LibraryTree } from "../../api/contracts";

/**
 * One workspace's library tree and the operations on it.
 *
 * Every operation names the tree revision it was based on. When the tree moved on for an
 * unrelated reason, the operation is retried once against the fresh tree; a note edit still
 * carries its own note revision, so another tab's edit to the same note is never overwritten.
 */
export function useLibrary(workspaceId: string) {
  const [tree, setTree] = useState<LibraryTree | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const latest = useRef<LibraryTree | null>(null);

  const reload = useCallback(async () => {
    try {
      const next = await getLibrary(workspaceId);
      latest.current = next;
      setTree(next);
      setError(null);
      return next;
    } catch (failure) {
      setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't load the library." }));
      return null;
    }
  }, [workspaceId]);

  useEffect(() => { setTree(null); latest.current = null; void reload(); }, [reload]);

  const apply = useCallback(async (operation: LibraryOperation): Promise<LibraryResult> => {
    const base = latest.current ?? await reload();
    if (!base) throw new ApiError({ code: "offline", message: "Couldn't load the library." });
    let result: LibraryResult;
    try {
      result = await applyLibraryOperation(workspaceId, operation, base.revision, newRequestId());
    } catch (failure) {
      if (!(failure instanceof ApiError) || failure.code !== "stale_revision" || !("current_revision" in failure.details)) throw failure;
      const fresh = await reload();
      if (!fresh) throw failure;
      result = await applyLibraryOperation(workspaceId, operation, fresh.revision, newRequestId());
    }
    await reload();
    return result;
  }, [workspaceId, reload]);

  return { tree, error, reload, apply };
}

/** Folders in tree order, with their depth, for "Move to" choices. */
export function folderChoices(nodes: LibraryNode[], exclude: string | null, depth = 0): { id: string; title: string; depth: number }[] {
  return nodes.flatMap((node) => node.kind !== "folder" || node.id === exclude ? []
    : [{ id: node.id, title: node.title, depth }, ...folderChoices(node.children ?? [], exclude, depth + 1)]);
}

export function findNode(nodes: LibraryNode[], id: string): { node: LibraryNode; parent: LibraryNode | null; siblings: LibraryNode[] } | null {
  for (const node of nodes) {
    if (node.id === id) return { node, parent: null, siblings: nodes };
    const inner = findNode(node.children ?? [], id);
    if (inner) return { ...inner, parent: inner.parent ?? node };
  }
  return null;
}
