import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getNote, noteDownloadUrl, noteViewUrl } from "../../api/client";
import type { Note } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { ReviewPanel } from "../review/ReviewPanel";
import { KIND_LABEL } from "./LibraryBrowser";

/**
 * Reads one note. Stored HTML is only ever shown inside a sandboxed frame with an empty
 * allowlist, loaded from the server's inert view route; it is never mounted as app markup.
 */
export function NoteReader({ noteId, version, onEdit, onWriteBeside, compact = false }: {
  noteId: string;
  /** Bumped by the parent after a save, so the reader reloads. */
  version?: number;
  onEdit?: (note: Note) => void;
  onWriteBeside?: (note: Note) => void;
  compact?: boolean;
}) {
  const [note, setNote] = useState<Note | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [revision, setRevision] = useState<string | null>(null);

  const generation = useRef(0);
  const load = useCallback(async () => {
    const token = ++generation.current;
    setError(null);
    try {
      const loaded = await getNote(noteId);
      if (token !== generation.current) return;
      setNote(loaded);
      const cited = new URLSearchParams(window.location.search).get("revision");
      setRevision(cited && loaded.revisions.some((r) => r.id === cited) ? cited : loaded.revision);
    } catch (failure) {
      if (token !== generation.current) return;
      setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't open the note." }));
    }
  }, [noteId]);
  useEffect(() => { setNote(null); void load(); return () => { ++generation.current; }; }, [load, version]);

  if (error?.code === "not_found" || error?.code === "route_missing") {
    return <EmptyState title="This note isn't here">It may have been deleted, or the link is wrong. Notes keep their link when they move, so an old link still works while the note exists.</EmptyState>;
  }
  if (error) return <Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} />;
  if (!note || !revision) return <Loading label="Opening the note…" />;

  const shown = note.revisions.find((r) => r.id === revision);
  const newestFirst = [...note.revisions].sort((a, b) => b.number - a.number);
  const isCurrent = revision === note.current_revision;

  return <article className={`note-reader${compact ? " compact" : ""}`} aria-labelledby={`note-${note.id}`}>
    <header className="reader-header">
      <div>
        <p className="eyebrow"><span className={`kind-badge kind-${note.kind}`}>{KIND_LABEL[note.kind]}</span>{note.trashed ? " · In the trash" : ""}</p>
        <h2 id={`note-${note.id}`}>{note.title}</h2>
        <p className="muted">{shown ? `Version ${shown.number} of ${note.revisions.length} · ${shown.author === "owner" ? "by you" : "by the assistant"}` : ""}</p>
      </div>
      <div className="reader-actions">
        {note.revisions.length > 1 && <div className="field inline">
          <label htmlFor={`version-${note.id}`}>Version</label>
          <select id={`version-${note.id}`} value={revision} onChange={(e) => setRevision(e.target.value)}>
            {newestFirst.map((r) => <option key={r.id} value={r.id}>Version {r.number}{r.id === note.current_revision ? " (current)" : ""}</option>)}
          </select>
        </div>}
        <a className="button button-ghost" href={noteDownloadUrl(note.id, revision)} download><Icon name="download" size={18} />Download</a>
        {note.kind === "my_note" && onEdit && isCurrent && !note.trashed && <Button type="button" variant="outline" onClick={() => onEdit(note)}><Icon name="pen" size={18} />Edit</Button>}
        {note.kind === "study_guide" && onWriteBeside && !note.trashed && <Button type="button" variant="outline" onClick={() => onWriteBeside({ ...note, revision })}><Icon name="pen" size={18} />Write my note on this</Button>}
      </div>
    </header>
    {!isCurrent && <p className="callout">You're reading an earlier version. The current one is version {note.revision_number}.</p>}
    <iframe key={revision} className="reader-frame" title={note.title} sandbox="" referrerPolicy="no-referrer" loading="lazy" src={noteViewUrl(note.id, revision)} />
    {note.kind === "my_note" && isCurrent && !note.trashed && <ReviewPanel key={note.id} note={note} onAccepted={() => void load()} />}
  </article>;
}
