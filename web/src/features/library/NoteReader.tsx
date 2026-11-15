import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, getNote, noteDownloadUrl, noteViewUrl } from "../../api/client";
import type { Note } from "../../api/contracts";
import { navigate, useSearch } from "../../router";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { NoteLinksPanel } from "../maps/MapGraph";
import { MakeRecall } from "../recall/MakeRecall";
import { ReviewPanel } from "../review/ReviewPanel";
import { KIND_LABEL } from "./LibraryBrowser";
import { NoteLearningPanel } from "./NoteLearningPanel";

/**
 * Reads one note. Stored HTML is only ever shown inside a sandboxed frame with an empty
 * allowlist, loaded from the server's inert view route; it is never mounted as app markup.
 */
export function NoteReader({ noteId, version, onEdit, onWriteBeside, compact = false, focusOnOpen = false }: {
  noteId: string;
  /** Bumped by the parent after a save, so the reader reloads. */
  version?: number;
  onEdit?: (note: Note) => void;
  onWriteBeside?: (note: Note) => void;
  compact?: boolean;
  focusOnOpen?: boolean;
}) {
  const [note, setNote] = useState<Note | null>(null);
  const [compactReading, setCompactReading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const search = useSearch();
  const requestedRevision = new URLSearchParams(search).get("revision");
  const revision = requestedRevision ?? note?.revision ?? null;
  const chooseRevision = (next: string | null) => {
    const query = new URLSearchParams(search);
    if (next) query.set("revision", next); else query.delete("revision");
    navigate(`${window.location.pathname}${query.size ? `?${query}` : ""}${window.location.hash}`);
  };

  const generation = useRef(0);
  const load = useCallback(async () => {
    const token = ++generation.current;
    setError(null);
    try {
      const loaded = await getNote(noteId);
      if (token !== generation.current) return;
      setNote(loaded);
    } catch (failure) {
      if (token !== generation.current) return;
      setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't open the note." }));
    }
  }, [noteId]);
  useEffect(() => { setNote(null); void load(); return () => { ++generation.current; }; }, [load, version]);

  const content = (children: ReactNode, ready = true, state = "available") => <NoteReadingPane identity={`${noteId}:${state}`} ready={ready} focusOnOpen={focusOnOpen}>{children}</NoteReadingPane>;

  if (error?.code === "not_found" || error?.code === "route_missing") {
    return content(<EmptyState title="This note isn't here">It may have been deleted, or the link is wrong. Notes keep their link when they move, so an old link still works while the note exists.</EmptyState>, true, "unavailable");
  }
  if (error) return content(<Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} />, true, "error");
  if (!note || note.id !== noteId || !revision) return content(<Loading label="Opening the note…" />, false);

  const shown = note.revisions.find((r) => r.id === revision);
  if (!shown) return content(<EmptyState title="The requested version isn't available" action={<Button variant="outline" onClick={() => chooseRevision(null)}>Open current version</Button>}>
    This link names a version that could not be found. No other version has been substituted.
  </EmptyState>, true, "missing-version");
  const newestFirst = [...note.revisions].sort((a, b) => b.number - a.number);
  const isCurrent = revision === note.current_revision;

  return content(<article className={`note-reader${compact ? " compact" : ""}`} aria-labelledby={`note-${note.id}`}>
    <header className="reader-header">
      <div>
        <p className="eyebrow"><span className={`kind-badge kind-${note.kind}`}>{KIND_LABEL[note.kind]}</span>{note.trashed ? " · In the trash" : ""}</p>
        <h2 id={`note-${note.id}`} tabIndex={-1}>{note.title}</h2>
        <p className="muted">{shown ? `Version ${shown.number} of ${note.revisions.length} · ${shown.author === "owner" ? "by you" : "by the assistant"}` : ""}</p>
      </div>
      <div className="reader-actions">
        {note.revisions.length > 1 && <div className="field inline">
          <label htmlFor={`version-${note.id}`}>Version</label>
          <select id={`version-${note.id}`} value={revision} onChange={(e) => chooseRevision(e.target.value)}>
            {newestFirst.map((r) => <option key={r.id} value={r.id}>Version {r.number}{r.id === note.current_revision ? " (current)" : ""}</option>)}
          </select>
        </div>}
        <Button aria-pressed={compactReading} onClick={() => setCompactReading(value => !value)}>Compact reading</Button>
        <a className="button button-ghost" href={noteDownloadUrl(note.id, revision)} download><Icon name="download" size={18} />Download</a>
        {note.kind === "my_note" && onEdit && isCurrent && !note.trashed && <Button type="button" variant="outline" onClick={() => note.representation === "notebook" ? navigate(`/notebooks/pages/${note.id}?workspace=${encodeURIComponent(note.workspace_id)}`) : onEdit(note)}><Icon name="pen" size={18} />Edit</Button>}
        {isCurrent && !note.trashed && <MakeRecall key={note.current_revision} workspaceId={note.workspace_id} kind="note" id={note.id} name={note.title} />}
        {note.kind === "study_guide" && onWriteBeside && !note.trashed && <Button type="button" variant="outline" onClick={() => onWriteBeside({ ...note, revision })}><Icon name="pen" size={18} />Write my note on this</Button>}
      </div>
    </header>
    {!isCurrent && <p className="callout">You're reading an earlier version. The current one is version {note.revision_number}.</p>}
    {!note.trashed && <NoteLearningPanel key={`${note.id}:${revision}`} noteId={note.id} revisionId={revision} />}
    <StoredDocument key={`${note.id}:${revision}`} note={note} revision={revision} compactReading={compactReading} />
    {isCurrent && !note.trashed && <NoteLinksPanel noteId={note.id} workspaceId={note.workspace_id} version={version} />}
    {note.kind === "my_note" && note.representation !== "notebook" && isCurrent && !note.trashed && <ReviewPanel key={note.id} note={note} onAccepted={() => void load()} />}
  </article>);
}

/** Focus once per opened note, including unavailable versions, without moving focus on refresh. */
function NoteReadingPane({ identity, ready, focusOnOpen, children }: { identity: string; ready: boolean; focusOnOpen: boolean; children: ReactNode }) {
  const pane = useRef<HTMLDivElement>(null);
  const focused = useRef<string | null>(null);
  useEffect(() => {
    if (!ready || !focusOnOpen || !pane.current || focused.current === identity) return;
    focused.current = identity;
    const target = pane.current.querySelector<HTMLElement>("h2[tabindex]") ?? pane.current;
    target.focus({ preventScroll: true });
    pane.current.scrollIntoView({ block: "start" });
  }, [identity, ready, focusOnOpen]);
  return <div ref={pane} className="note-reading-pane" role="region" aria-label="Note content" tabIndex={-1}>{children}</div>;
}

/** A sandbox load event cannot establish HTTP success or inspect the document's contents. */
function StoredDocument({ note, revision, compactReading }: { note: Note; revision: string; compactReading: boolean }) {
  const [state, setState] = useState<"loading" | "loaded" | "failed" | "slow">("loading");
  const [attempt, setAttempt] = useState(0);
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => { const element = frame.current; const failed = () => setState("failed"); element?.addEventListener("error", failed); return () => element?.removeEventListener("error", failed); }, [attempt]);
  useEffect(() => {
    const timer = setTimeout(() => setState(previous => previous === "loading" ? "slow" : previous), 15000);
    return () => clearTimeout(timer);
  }, [attempt]);
  const retry = () => { setState("loading"); setAttempt(value => value + 1); };
  return <section aria-label="Stored document" aria-busy={state === "loading"}>
    {state === "loading" && <Loading label="Loading the stored document…" />}
    {state === "failed" && <Notice notice={{ message: "The stored document could not be loaded in this reader. Its title and version are still available.", action: { label: "Retry document", run: retry } }} />}
    {state === "slow" && <Notice notice={{ message: "The reader is still waiting. Open the stored version directly, download it, or retry this document.", action: { label: "Retry document", run: retry } }} />}
    <div className="form-actions">
      <a className="button button-outline" href={noteViewUrl(note.id, revision)} target="_blank" rel="noopener noreferrer">Open stored version</a>
      <a className="button button-ghost" href={noteDownloadUrl(note.id, revision)} download>Download stored version</a>
      {state === "loaded" && <Button onClick={retry}>Reload document</Button>}
    </div>
    <p className="muted">If the embedded page is blank or shows an error, open or download this exact version. The reader cannot inspect the isolated document to verify its response.</p>
    <iframe ref={frame} key={attempt} className={`reader-frame${compactReading ? " small" : ""}`} title={note.title} sandbox="" referrerPolicy="no-referrer" loading="lazy" src={noteViewUrl(note.id, revision)} onLoad={() => setState("loaded")} />
  </section>;
}
