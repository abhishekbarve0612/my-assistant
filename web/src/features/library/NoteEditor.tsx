import { useState, type FormEvent } from "react";
import { ApiError, getNote } from "../../api/client";
import type { LibraryOperation, LibraryResult, Note } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Notice, type NoticeState } from "../../ui/Notice";

/** Plain text of stored HTML, parsed inertly: nothing is mounted or run. */
export function textOf(content: string, format: Note["format"]): string {
  if (format === "markdown") return content;
  return new DOMParser().parseFromString(content, "text/html").body.textContent ?? "";
}

type Target =
  | { kind: "edit"; note: Note }
  | { kind: "new"; parentId: string | null; title: string };

/**
 * The owner's editor for my notes. A save names the note revision it started from; if the note
 * changed elsewhere, the owner's unsaved text stays put and both versions are shown.
 */
export function NoteEditor({ target, apply, onSaved, onCancel }: {
  target: Target;
  apply: (operation: LibraryOperation) => Promise<LibraryResult>;
  onSaved: (result: LibraryResult) => void;
  onCancel: () => void;
}) {
  const existing = target.kind === "edit" ? target.note : null;
  const [title, setTitle] = useState(existing?.title ?? (target.kind === "new" ? target.title : ""));
  const [text, setText] = useState(existing?.content ?? "");
  const [base, setBase] = useState(existing?.revision ?? null);
  const [conflict, setConflict] = useState<Note | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const format = existing?.format ?? "markdown";
  const body = format === "html" ? { html: text } : { markdown: text };

  const save = async (revision: string | null) => {
    if (!title.trim() || busy) return;
    setBusy(true); setNotice(null);
    try {
      const result = existing
        ? await apply({ type: "edit_note", note_id: existing.id, expected_note_revision: revision ?? existing.revision, ...(title.trim() !== existing.title ? { title: title.trim() } : {}), ...body })
        : await apply({ type: "create_note", kind: "my_note", parent_id: target.kind === "new" ? target.parentId : null, title: title.trim(), ...body });
      setConflict(null);
      onSaved(result);
    } catch (error) {
      if (existing && error instanceof ApiError && error.code === "stale_revision") {
        try {
          const latest = await getNote(existing.id);
          setConflict(latest);
          setBase(latest.revision);
        } catch {
          setNotice({ message: "This note changed somewhere else, and the latest version couldn't be loaded. Your text is still here." });
        }
      } else {
        setNotice({ message: error instanceof ApiError ? error.message : "Couldn't save. Your text is still here; try again." });
      }
    } finally { setBusy(false); }
  };

  const submit = (event: FormEvent) => { event.preventDefault(); void save(base); };

  return <form className="note-editor" onSubmit={submit}>
    <div className="field">
      <label htmlFor="note-title">Title</label>
      <input id="note-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
    </div>
    {conflict && <div className="conflict" role="alert">
      <p><strong>This note changed somewhere else</strong> since you started editing (now version {conflict.revision_number}). Your text is still in the editor.</p>
      <p className="muted">The latest saved version:</p>
      <blockquote className="latest-version">{textOf(conflict.content, conflict.format)}</blockquote>
      <div className="card-actions">
        <Button type="button" variant="primary" busy={busy} onClick={() => void save(conflict.revision)}>Save mine as the new version</Button>
        <Button type="button" variant="outline" disabled={busy} onClick={() => { setText(conflict.content); setTitle(conflict.title); setConflict(null); }}>Use the latest instead</Button>
      </div>
    </div>}
    <div className="field grow">
      <label htmlFor="note-body">Your note</label>
      <textarea id="note-body" value={text} onChange={(e) => setText(e.target.value)} rows={14} spellCheck
        placeholder="Write what you understood, in your own words. Rough is fine." aria-describedby="note-body-hint" />
      <small id="note-body-hint">{format === "markdown" ? "Markdown works: # headings, - lists, `code`." : "This version is HTML."} The assistant can review it, but never changes it.</small>
    </div>
    <Notice notice={notice} />
    <div className="card-actions">
      <Button type="submit" variant="primary" busy={busy && !conflict} disabled={!title.trim() || !!conflict}>Save</Button>
      <Button type="button" onClick={onCancel} disabled={busy}>Cancel</Button>
    </div>
  </form>;
}
