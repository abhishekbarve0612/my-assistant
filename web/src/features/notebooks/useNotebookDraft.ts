import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import {
  checkpointNotebook,
  commitNotebook,
  getNotebookDraft,
} from "../../api/notebooks";
import type { NotebookDocument, PageState } from "../../api/notebooksTypes";
import { emptyDocument } from "./document";
import {
  deviceIdentity,
  draftKey,
  readLocalDraft,
  writeLocalDraft,
  tabIdentity,
  type DraftEnvelope,
} from "./localDrafts";
export function useNotebookDraft(
  ownerId: string,
  workspaceId: string,
  pageId: string,
  parentId: string | null,
  onCommitted?: (state: PageState) => void,
) {
  const device = useRef(deviceIdentity()).current,
    tab = useRef(tabIdentity()).current;
  const key = draftKey(ownerId, workspaceId, pageId, device, tab);
  const [readOnly, setReadOnly] = useState(false);
  const initial = readLocalDraft(key) ?? {
    document: emptyDocument(),
    generation: 0,
    draftRevision: 0,
    noteRevision: null,
    checkpointId: null,
    parentId,
    pending: null,
  };
  const state = useRef<DraftEnvelope>(initial);
  const [document, setDocument] = useState(initial.document);
  const [status, setStatus] = useState("On this device");
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const blocked = useRef(false);
  const busy = useRef<Promise<PageState | null> | null>(null),
    changed = useRef(false),
    lastCheckpoint = useRef(0),
    mounted = useRef(true);
  const persist = () => {
    if (!writeLocalDraft(key, state.current)) {
      setStatus("Save failed");
      setError(
        "Storage is unavailable. Copy or export your writing before leaving.",
      );
      return false;
    }
    return true;
  };
  const update = (next: NotebookDocument, contentOnly = false) => {
    if (!state.current.pending) blocked.current = false;
    if (contentOnly)
      next = { ...state.current.document, content: next.content };
    state.current = {
      ...state.current,
      document: next,
      generation: state.current.generation + 1,
    };
    changed.current = true;
    setDocument(next);
    setStatus(navigator.onLine ? "On this device" : "Offline");
    persist();
  };
  const run = async (
    kind: "checkpoint" | "commit",
  ): Promise<PageState | null> => {
    if (busy.current) {
      await busy.current;
      if (kind === "commit") return run(kind);
      return null;
    }
    const work = async () => {
      const snapshot = state.current;
      const generation = snapshot.pending?.generation ?? snapshot.generation;
      if (!snapshot.pending && kind === "checkpoint" && !changed.current)
        return null;
      if (!snapshot.pending && kind === "commit" && !snapshot.checkpointId)
        return null;
      const pending = snapshot.pending ?? {
        kind,
        generation,
        body:
          kind === "checkpoint"
            ? {
                document: snapshot.document,
                base_draft_revision: snapshot.draftRevision,
                expected_note_revision: snapshot.noteRevision,
                parent_id: snapshot.parentId,
                device_id: device,
                request_id: crypto.randomUUID(),
              }
            : {
                checkpoint_id: snapshot.checkpointId,
                expected_note_revision: snapshot.noteRevision,
                expected_tree_revision: null,
                request_id: crypto.randomUUID(),
              },
      };
      state.current = { ...state.current, pending };
      persist();
      setStatus("Saving");
      try {
        const result = await (
          pending.kind === "checkpoint" ? checkpointNotebook : commitNotebook
        )(workspaceId, pageId, pending.body);
        const same = state.current.generation === generation;
        if(!same)changed.current=true;
        state.current = {
          ...state.current,
          draftRevision: Math.max(
            state.current.draftRevision,
            result.draft_revision,
          ),
          checkpointId: result.checkpoint_id,
          noteRevision: result.note_revision,
          parentId: result.parent_id,
          pending: null,
        };
        if (pending.kind === "checkpoint") {
          lastCheckpoint.current = Date.now();
          if (same) changed.current = false;
        } else {
          if (same) {
            state.current.document = result.document;
            setDocument(result.document);
          }
          onCommitted?.(result);
        }
        persist();
        if (mounted.current) {
          setStatus(same ? "Saved to host" : "On this device");
          setError(null);
        }
        return result;
      } catch (e) {
        blocked.current = true;
        if (
          e instanceof ApiError &&
          ["stale_revision", "conflict", "invalid", "too_large"].includes(
            e.code,
          )
        ) {
          state.current = { ...state.current, pending: null };
          persist();
        }
        const conflict =
          e instanceof ApiError &&
          ["stale_revision", "conflict"].includes(e.code);
        setStatus(
          conflict ? "Conflict" : navigator.onLine ? "Save failed" : "Offline",
        );
        setError(
          e instanceof Error
            ? e.message
            : "Saving failed. Your writing is still here.",
        );
        throw e;
      }
    };
    busy.current = work();
    try {
      return await busy.current;
    } finally {
      busy.current = null;
    }
  };
  const flush = async () => {
    if (state.current.pending) await run(state.current.pending.kind);
    if (changed.current) await run("checkpoint");
    return run("commit");
  };
  const latest = useRef({ run, flush });
  latest.current = { run, flush };
  useEffect(() => {
    mounted.current = true;
    let active = true;
    const bootGeneration = state.current.generation;
    getNotebookDraft(workspaceId, pageId)
      .then((remote) => {
        if (!active) return;
        const local = readLocalDraft(key);
        if (
          state.current.generation === bootGeneration &&
          (!local || (!local.pending && local.generation === 0))
        ) {
          state.current = {
            document: remote.document,
            generation: 0,
            draftRevision: remote.draft_revision,
            noteRevision: remote.note_revision,
            checkpointId: remote.checkpoint_id,
            parentId: remote.parent_id,
            pending: null,
          };
          setDocument(remote.document);
          setStatus("Saved to host");
          persist();
        } else if (
          local &&
          (local.draftRevision !== remote.draft_revision ||
            local.noteRevision !== remote.note_revision)
        ) {
          setStatus("Conflict");
          setError(
            "Another editor has a different version. Your writing is preserved.",
          );
        }
        setReadOnly(remote.read_only);
        if (local?.pending) {
          setStatus("Save failed");
          setError(
            "An earlier save is unconfirmed. Recover the same request before saving again.",
          );
        } else if (
          local &&
          JSON.stringify(local.document) === JSON.stringify(remote.document)
        ) {
          setStatus("Saved to host");
          changed.current = false;
        }
        setReadOnly(remote.read_only);
        setReady(true);
      })
      .catch((e) => {
        if (active) {
          if (!(e instanceof ApiError && e.code === "not_found"))
            setError("Host unavailable; your local draft is available.");
          changed.current = !!readLocalDraft(key);
          setReady(true);
        }
      });
    return () => {
      active = false;
      mounted.current = false;
      persist();
    };
  }, [key]);
  useEffect(() => {
    if (!ready) return;
    const idle = setTimeout(() => {
      if (changed.current && !blocked.current)
        void latest.current.run("checkpoint").catch(() => {});
    }, 750);
    return () => clearTimeout(idle);
  }, [document, ready]);
  useEffect(() => {
    if (!ready) return;
    const timer = setInterval(() => {
      if (
        changed.current &&
        !blocked.current &&
        Date.now() - lastCheckpoint.current >= 5000
      )
        void latest.current.run("checkpoint").catch(() => {});
    }, 1000);
    const commit = setInterval(() => {
      if (state.current.checkpointId && !blocked.current)
        void latest.current.flush().catch(() => {});
    }, 30000);
    return () => {
      clearInterval(timer);
      clearInterval(commit);
    };
  }, [ready]);
  return {
    document,
    update,
    status,
    error,
    ready,
    readOnly,
    flush,
    checkpoint: () => run("checkpoint"),
    state,
    recoverLatest: async () => {
      const remote = await getNotebookDraft(workspaceId, pageId);
      state.current = {
        document: remote.document,
        generation: 0,
        draftRevision: remote.draft_revision,
        noteRevision: remote.note_revision,
        checkpointId: remote.checkpoint_id,
        parentId: remote.parent_id,
        pending: null,
      };
      changed.current = false;
      persist();
      setDocument(remote.document);
      setStatus("Saved to host");
      setError(null);
    },
    replace: (
      remote: PageState,
      expectedGeneration = state.current.generation,
    ) => {
      if (state.current.generation !== expectedGeneration) {
        state.current = {
          ...state.current,
          noteRevision: remote.note_revision,
          draftRevision: remote.draft_revision,
          checkpointId: remote.checkpoint_id,
        };
        persist();
        setStatus("On this device");
        return false;
      }
      state.current = {
        document: remote.document,
        generation: state.current.generation + 1,
        draftRevision: remote.draft_revision,
        noteRevision: remote.note_revision,
        checkpointId: remote.checkpoint_id,
        parentId: remote.parent_id,
        pending: null,
      };
      changed.current = false;
      persist();
      setDocument(remote.document);
      setStatus("Saved to host");
      return true;
    },
    retry: () =>
      state.current.pending ? run(state.current.pending.kind) : flush(),
  };
}
