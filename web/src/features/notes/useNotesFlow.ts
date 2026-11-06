import { useEffect, useRef, useState } from "react";
import { newRequestId } from "../../api/client";
import { ApiError } from "../../api/errors";
import type { Job } from "../../api/contracts";
import * as api from "../../api/notesWorkspace";
import { readDraft, useStoredDraft } from "../../drafts";

type Command =
  | { kind: "prepare"; requestId: string; input: api.NotesPreparationInput }
  | { kind: "generate"; requestId: string; input: api.ArticleInput }
  | { kind: "text"; requestId: string; text: string; name: string }
  | { kind: "url"; requestId: string; url: string }
  | { kind: "file"; requestId: string; name: string; size: number; digest: string }
  | { kind: "cancel"; requestId: string; jobId: string; target: "preparation" | "generation" };
interface EarlierRequest { id: string; kind: "preparation" | "generation"; state: Job["state"]; research?: api.NotesResearch; noteId?: string }
export interface NotesDraft {
  prompt: string; text: string; url: string; sourceIds: string[]; research: boolean;
  preparationId: string | null; generationId: string | null; approachId: string;
  answers: Record<string, string>; instructions: string; length: api.ArticleInput["length"];
  pending: Command | null;
  history?: EarlierRequest[];
}
const initial = (): NotesDraft => ({ prompt: "", text: "", url: "", sourceIds: [], research: false,
  preparationId: null, generationId: null, approachId: "", answers: {}, instructions: "", length: "standard", pending: null, history: [] });
const valid = (v: unknown): v is NotesDraft => {
  if (!v || typeof v !== "object") return false;
  const d = v as NotesDraft;
  return [d.prompt, d.text, d.url, d.instructions, d.approachId].every(x => typeof x === "string")
    && Array.isArray(d.sourceIds) && d.sourceIds.every(x => typeof x === "string")
    && typeof d.research === "boolean" && ["short", "standard", "deep"].includes(d.length)
    && (d.preparationId === null || typeof d.preparationId === "string")
    && (d.generationId === null || typeof d.generationId === "string")
    && !!d.answers && typeof d.answers === "object" && Object.values(d.answers).every(x => typeof x === "string")
    && (d.history === undefined || Array.isArray(d.history) && d.history.every(h => !!h && typeof h.id === "string" && ["preparation", "generation"].includes(h.kind) && typeof h.state === "string"))
    && (d.pending === null || !!d.pending && typeof d.pending.requestId === "string"
      && ["prepare", "generate", "text", "url", "file", "cancel"].includes(d.pending.kind));
};
export const running = (job: Job | null) => !!job && ["queued", "running", "retry_wait"].includes(job.state);

export function useNotesFlow(workspaceId: string, onImported: () => void) {
  const key = `notes-flow:${workspaceId}`;
  const draft = useStoredDraft(key, initial(), valid);
  const current = useRef(draft.value); current.current = draft.value;
  const writer = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [conflict, setConflict] = useState(false);
  const [importMissing, setImportMissing] = useState(false);
  const [preparation, setPreparation] = useState<Job | null>(null);
  const [generation, setGeneration] = useState<Job | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; writer.current?.abort(); }; }, []);

  function fresh() {
    const saved = readDraft(key, valid);
    if (saved && JSON.stringify(saved) !== JSON.stringify(current.current)) {
      setConflict(true); setError("Another tab updated this article request. Reload the saved request to continue.");
      return false;
    }
    return true;
  }
  function save(value: NotesDraft) { current.current = value; draft.setValue(value); }
  function update(patch: Partial<NotesDraft>) {
    if (writer.current || current.current.pending || !fresh()) return false;
    save({ ...current.current, ...patch });
    return true;
  }
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const ids = [draft.value.preparationId, draft.value.generationId] as const;
      try {
        const jobs = await Promise.all(ids.map(id => id ? api.readNotesJob(id, controller.signal) : Promise.resolve(null)));
        if (!alive) return;
        setPreparation(jobs[0]); setGeneration(jobs[1]);
        if (jobs.some(running)) timer = setTimeout(() => void poll(), 2000);
      } catch (failure) {
        if (alive) setError(failure instanceof Error ? failure.message : "Couldn't read progress. Refresh status to try again.");
      }
    }
    void poll();
    return () => { alive = false; controller.abort(); clearTimeout(timer); };
  }, [draft.value.preparationId, draft.value.generationId, tick]);

  function imported(sourceId: string, command: Command) {
    save({ ...current.current, pending: null,
      sourceIds: [...new Set([...current.current.sourceIds, sourceId])],
      ...(command.kind === "text" ? { text: "" } : command.kind === "url" ? { url: "" } : {}),
    });
    setImportMissing(false); setNotice("Material added. It is selected for this article."); onImported();
  }

  async function perform(command: Command, file?: File, replay = false) {
    if (writer.current || !fresh()) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(""); setNotice("");
    try {
      let job: Job | null = null;
      let sourceId: string | null = null;
      switch (command.kind) {
        case "prepare": job = await api.prepareNotes(workspaceId, command.input, command.requestId, controller.signal); break;
        case "generate": job = await api.generateArticle(workspaceId, command.input, command.requestId, controller.signal); break;
        case "cancel": job = await api.cancelNotesJob(command.jobId, command.requestId, controller.signal); break;
        case "text": sourceId = (await api.importNotesText(workspaceId, command.text, command.name, command.requestId, controller.signal)).source_id; break;
        case "url": sourceId = (await api.importNotesUrl(workspaceId, command.url, command.requestId, controller.signal)).source_id; break;
        case "file": {
          if (!file) {
            const result = await api.readImportReceipt(workspaceId, command.requestId, controller.signal);
            if (!result) throw new Error("The import is not confirmed yet. Check again, or select the original file to retry the same import.");
            sourceId = result.source_id;
          } else sourceId = (await api.importNotesFile(workspaceId, file, command.requestId, controller.signal)).source_id;
          break;
        }
      }
      if (controller.signal.aborted || !fresh()) return;
      if (current.current.pending?.requestId !== command.requestId) return;
      if (sourceId) imported(sourceId, command);
      else if (job) {
        save({ ...current.current, pending: null,
          ...(command.kind === "prepare" ? { preparationId: job.id, generationId: null } : {}),
          ...(command.kind === "generate" ? { generationId: job.id } : {}),
        });
        if (command.kind === "prepare" || command.kind === "cancel" && command.target === "preparation") setPreparation(job);
        else setGeneration(job);
        setTick(t => t + 1);
      }
    } catch (failure) {
      if (!controller.signal.aborted && fresh()) {
        // A rejected replay says nothing about whether the original send committed.
        const refused = !replay && failure instanceof ApiError && failure.status >= 400 && failure.status < 500
          && ["invalid", "stale_revision", "not_found", "request_id_required", "url_invalid", "url_blocked", "fetch_too_large", "fetch_unsupported_type"].includes(failure.code);
        if (refused) save({ ...current.current, pending: null });
        setError(failure instanceof Error ? failure.message : "The result is unconfirmed. Check the original request.");
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  }

  function start(command: Command) {
    if (writer.current || current.current.pending || !fresh()) return;
    save({ ...current.current, pending: command }); void perform(command);
  }
  async function reconcile() {
    const command = current.current.pending;
    if (!command || writer.current || !fresh()) return;
    if (!["file", "text", "url"].includes(command.kind)) { await perform(command, undefined, true); return; }
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError("");
    try {
      const result = await api.readImportReceipt(workspaceId, command.requestId, controller.signal);
      if (controller.signal.aborted || !fresh() || current.current.pending?.requestId !== command.requestId) return;
      if (result) imported(result.source_id, command);
      else { setImportMissing(true); setError("The import is not confirmed yet. Check again or explicitly retry the original import."); }
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Couldn't check the import result.");
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  }
  const brief = preparation?.state === "succeeded" && preparation.result?.brief
    ? preparation.result as unknown as api.NotesPreparation : null;
  function prepare() {
    if (current.current.text.trim() || current.current.url.trim()) {
      setError("Add the pasted text or URL to your material before reviewing the approach."); return;
    }
    if (!current.current.sourceIds.length && !(current.current.prompt.trim() && current.current.research)) {
      setError("Add material, or describe a topic and include web research."); return;
    }
    start({ kind: "prepare", requestId: newRequestId(), input: {
      source_ids: current.current.sourceIds, prompt: current.current.prompt, research: current.current.research,
    } });
  }
  function generate() {
    if (!brief || !current.current.preparationId) return;
    start({ kind: "generate", requestId: newRequestId(), input: {
      preparation_id: current.current.preparationId, approach_id: current.current.approachId || brief.brief.recommended_approach,
      answers: current.current.answers, instructions: current.current.instructions, length: current.current.length,
    } });
  }
  async function upload(file: File) {
    if (writer.current || !fresh()) return;
    setError("");
    if (file.size > 10 * 1024 * 1024) { setError("Choose a file smaller than 10 MiB."); return; }
    try {
      const digest = await api.fileDigest(file);
      if (!mounted.current || !fresh() || writer.current) return;
      const existing = current.current.pending;
      if (existing && (existing.kind !== "file" || existing.digest !== digest || existing.name !== file.name || existing.size !== file.size)) {
        setError("Select the original file. Its name and contents must match the pending import."); return;
      }
      const command: Command = existing || { kind: "file", requestId: newRequestId(), name: file.name, size: file.size, digest };
      save({ ...current.current, pending: command }); await perform(command, file, !!existing);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Couldn't read the file."); }
  }
  function setAside(target: "preparation" | "generation") {
    if (writer.current || current.current.pending || !fresh()) return;
    const job = target === "preparation" ? preparation : generation;
    if (job?.state !== "needs_reconciliation") return;
    const history = [...(current.current.history ?? []).filter(h => h.id !== job.id), {
      id: job.id, kind: target, state: job.state,
      ...(job.result?.research ? { research: job.result.research as unknown as api.NotesResearch } : {}),
    }];
    save({ ...current.current, history,
      ...(target === "preparation" ? { preparationId: null, generationId: null, approachId: "", answers: {} } : { generationId: null }),
    });
    if (target === "preparation") { setPreparation(null); onImported(); }
    setGeneration(null); setError(""); setNotice("The unconfirmed request is kept under Earlier requests.");
  }
  async function refreshEarlier(id: string) {
    if (writer.current || current.current.pending || !fresh()) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true);
    try {
      const job = await api.readNotesJob(id, controller.signal);
      if (controller.signal.aborted || !fresh()) return;
      save({ ...current.current, history: (current.current.history ?? []).map(h => h.id === id ? {
        ...h, state: job.state,
        ...(job.result?.research ? { research: job.result.research as unknown as api.NotesResearch } : {}),
        ...(typeof job.result?.note_id === "string" ? { noteId: job.result.note_id } : {}),
      } : h) });
    } catch (failure) { if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Couldn't read the earlier request."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  }
  return {
    draft, busy, error, notice, conflict, importMissing, preparation, generation, brief, update, prepare, generate, upload,
    refresh: () => setTick(t => t + 1),
    reconcile: () => void reconcile(),
    retryImport: () => { const command = current.current.pending; if (importMissing && command && ["text", "url"].includes(command.kind)) void perform(command, undefined, true); },
    setAside, refreshEarlier: (id: string) => void refreshEarlier(id),
    reloadSaved: () => { const saved = readDraft(key, valid); if (saved) { save(saved); setConflict(false); setError(""); } },
    addText: () => {
      if (!current.current.text.trim()) return;
      const requestId = newRequestId();
      start({ kind: "text", requestId, text: current.current.text, name: `Pasted material ${requestId.slice(0, 8)}` });
    },
    addUrl: () => {
      try { const u = new URL(current.current.url); if (!["http:", "https:"].includes(u.protocol)) throw Error(); }
      catch { setError("Enter a public http or https URL."); return; }
      start({ kind: "url", requestId: newRequestId(), url: current.current.url });
    },
    cancel: (target: "preparation" | "generation") => {
      const job = target === "preparation" ? preparation : generation;
      if (job) start({ kind: "cancel", requestId: newRequestId(), jobId: job.id, target });
    },
    back: () => { if (update({ preparationId: null, generationId: null, approachId: "", answers: {} })) { setPreparation(null); setGeneration(null); onImported(); } },
    returnToApproach: () => { if (update({ generationId: null })) setGeneration(null); },
    reset: () => { if (!writer.current && !current.current.pending && fresh()) { save({ ...initial(), history: current.current.history ?? [] }); setPreparation(null); setGeneration(null); setError(""); setNotice(""); } },
  };
}
