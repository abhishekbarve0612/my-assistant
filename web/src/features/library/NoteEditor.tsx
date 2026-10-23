import { useState, type FormEvent } from "react";
import { ApiError, getNote } from "../../api/client";
import type { LibraryOperation, LibraryResult, Note } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Notice, type NoticeState } from "../../ui/Notice";

/** Plain text of stored HTML, parsed inertly: nothing is mounted or run. */
export function textOf(content: string, format: Note["format"]): string {
  if (format === "markdown") return content;
  return new DOMParser().parseFromString(content, "text/html").body.textContent ?? "";
}

type Target =
  | { kind: "edit"; note: Note }
  | { kind: "new"; parentId: string | null; title: string };

interface NoteDraft { title: string; text: string; base: string | null; format: Note["format"] }
const isNoteDraft = (value: unknown): value is NoteDraft => {
  if (!value || typeof value !== "object") return false;
  const draft = value as Partial<NoteDraft>;
  return typeof draft.title === "string" && typeof draft.text === "string" && (draft.base === null || typeof draft.base === "string") && (draft.format === "html" || draft.format === "markdown");
};

/**
 * The owner's editor for my notes. A save names the note revision it started from; if the note
 * changed elsewhere, the owner's unsaved text stays put and both versions are shown.
 */
export function NoteEditor({ target, apply, onSaved, onCancel, workspaceId = "local", draftIdentity }: {
  target: Target;
  apply: (operation: LibraryOperation) => Promise<LibraryResult>;
  onSaved: (result: LibraryResult) => void;
  onCancel: () => void;
  workspaceId?: string;
  draftIdentity?: string;
}) {
  const existing = target.kind === "edit" ? target.note : null;
  const identity = existing ? `note:${existing.id}` : `note-new:${workspaceId}:${draftIdentity ?? (target.kind === "new" ? target.parentId ?? "root" : "root")}`;
  const initial: NoteDraft = { title: existing?.title ?? (target.kind === "new" ? target.title : ""), text: existing?.content ?? "", base: existing?.revision ?? null, format: existing?.format ?? "markdown" };
  const stored = useStoredDraft(identity, initial, isNoteDraft);
  const { title, text, base, format } = stored.value;
  const setTitle = (value: string) => stored.setValue(previous => ({ ...previous, title: value }));
  const setText = (value: string) => stored.setValue(previous => ({ ...previous, text: value }));
  const [conflict, setConflict] = useState<Note | null>(() => existing && stored.recovered && base !== existing.revision ? existing : null);
  const [discarding, setDiscarding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const body = format === "html" ? { html: text } : { markdown: text };

  const save = async (revision: string | null) => {
    if (!title.trim() || busy) return;
    setBusy(true); setNotice(null);
    try {
      const result = existing
        ? await apply({ type: "edit_note", note_id: existing.id, expected_note_revision: revision ?? existing.revision, ...(title.trim() !== existing.title ? { title: title.trim() } : {}), ...body })
        : await apply({ type: "create_note", kind: "my_note", parent_id: target.kind === "new" ? target.parentId : null, title: title.trim(), ...body });
      setConflict(null);
      stored.clear();
      onSaved(result);
    } catch (error) {
      if (existing && error instanceof ApiError && error.code === "stale_revision") {
        try {
          const latest = await getNote(existing.id);
          setConflict(latest);
        } catch {
          setNotice({ message: "This note changed somewhere else, and the latest version couldn't be loaded. Your text is still here." });
        }
      } else {
        setNotice({ message: error instanceof ApiError ? error.message : "Couldn't save. Your text is still here; try again." });
      }
    } finally { setBusy(false); }
  };

  const submit = (event: FormEvent) => { event.preventDefault(); void save(base); };

  return <form className="note-editor" noValidate onSubmit={submit}>
    <div className="field">
      <label htmlFor="note-title">Title</label>
      <input id="note-title" value={title} maxLength={200} disabled={busy} onChange={(e) => setTitle(e.target.value)} />
    </div>
    {conflict && <div className="conflict" role="alert">
      <p><strong>This note changed somewhere else</strong> since you started editing (now version {conflict.revision_number}). Your text is still in the editor.</p>
      <p className="muted">The latest saved version:</p>
      <blockquote className="latest-version">{textOf(conflict.content, conflict.format)}</blockquote>
      <div className="card-actions">
        <Button type="button" variant="primary" busy={busy} onClick={() => void save(conflict.revision)}>Save mine as the new version</Button>
        <Button type="button" variant="outline" disabled={busy} onClick={() => { stored.setValue({ text: conflict.content, title: conflict.title, base: conflict.revision, format: conflict.format }); setConflict(null); }}>Use the latest instead</Button>
      </div>
    </div>}
    <div className="field grow">
      <label htmlFor="note-body">Your note</label>
      <textarea id="note-body" value={text} disabled={busy} onChange={(e) => setText(e.target.value)} rows={14} spellCheck
        placeholder="Write what you understood, in your own words. Rough is fine." aria-describedby="note-body-hint" />
      <small id="note-body-hint">{format === "markdown" ? "Markdown works: # headings, - lists, `code`." : "This version is HTML."} The assistant can review it, but never changes it.</small>
    </div>
    <Notice notice={notice} />
    {stored.status === "saved" && <p className="muted draft-status" role="status">{stored.recovered ? "Recovered draft." : "Draft saved on this Mac."} Save adds it to your note history.</p>}
    {stored.status === "unavailable" && <p className="field-error" role="status">Your text is here, but local draft storage is unavailable. Save or copy it before leaving.</p>}
    <div className="card-actions">
      <Button type="submit" variant="primary" busy={busy && !conflict} disabled={!title.trim() || !!conflict}>Save</Button>
      <Button type="button" onClick={onCancel} disabled={busy}>Cancel</Button>
      {stored.status !== "empty" && <Button type="button" onClick={() => setDiscarding(true)} disabled={busy}>Discard draft</Button>}
    </div>
    {discarding && <Dialog title="Discard this draft?" onClose={() => setDiscarding(false)}>
      <p>Your unfinished writing will be removed from this Mac. The saved note stays in your library.</p>
      <div className="card-actions">
        <Button type="button" onClick={() => setDiscarding(false)}>Keep writing</Button>
        <Button type="button" variant="outline" onClick={() => { stored.clear(); setDiscarding(false); onCancel(); }}>Discard draft</Button>
      </div>
    </Dialog>}
  </form>;
}
