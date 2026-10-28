import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { getNote } from "../../api/client";
import { readDraft, useStoredDraft } from "../../drafts";
import type { LibraryOperation, LibraryResult, MaterialRef, Note } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { Link, paths } from "../../router";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { SourcesView, type SourceCollectionState } from "../sources/SourcesView";
import { LibraryBrowser } from "./LibraryBrowser";
import { NoteEditor } from "./NoteEditor";
import { NoteReader } from "./NoteReader";
import { useLibrary } from "./useLibrary";
import { MaterialSearch } from "../sources/MaterialSearch";
import { StudyGuideForm } from "./StudyGuideForm";

type Writing =
  | { kind: "edit"; note: Note }
  | { kind: "new"; parentId: string | null; title: string; beside: string | null; against?: MaterialRef[] };

type WritingSelector = { kind: "edit"; noteId: string } | Extract<Writing, { kind: "new" }>;
const validSelector = (value: unknown): value is WritingSelector => !!value && typeof value === "object" && "kind" in value && (value.kind === "edit" ? "noteId" in value && typeof value.noteId === "string" : value.kind === "new" && "title" in value && typeof value.title === "string" && "parentId" in value && "beside" in value);

/**
 * A workspace's material: the library tree (and its sources), a reader, and the owner's editor.
 * A my note can be written beside the study guide it is about.
 */
export function LibraryStudio({ workspaceId, noteId, onOpen, showSources = false }: {
  workspaceId: string;
  noteId: string | null;
  onOpen: (id: string) => void;
  showSources?: boolean;
}) {
  const library = useLibrary(workspaceId);
  const [writing, setWriting] = useState<Writing | null>(null);
  const [version, setVersion] = useState(0);
  const [sourceState, setSourceState] = useState<SourceCollectionState>("loading");
  const [sourceReveal, setSourceReveal] = useState(0);
  const selector = useStoredDraft<WritingSelector | null>(`library-writing:${workspaceId}`, null, (v): v is WritingSelector | null => v === null || validSelector(v));
  const intent = useRef(0);
  const mainPane = useRef<HTMLDivElement>(null);
  const writingTrigger = useRef<HTMLElement | null>(null);
  const focusAfterRender = useRef<"editor" | "trigger" | null>(null);
  const [resumeError, setResumeError] = useState<string | null>(null);
  useLayoutEffect(() => {
    const destination = focusAfterRender.current;
    focusAfterRender.current = null;
    if (destination === "editor" && writing) {
      mainPane.current?.querySelector<HTMLInputElement>(".note-editor input")?.focus({ preventScroll: true });
      mainPane.current?.querySelector(".note-editor")?.scrollIntoView({ block: "start" });
    } else if (destination === "trigger" && !writing && writingTrigger.current?.isConnected) {
      writingTrigger.current.focus();
    }
  }, [writing]);
  const startWriting = (next: Writing) => {
    ++intent.current;
    writingTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    focusAfterRender.current = "editor";
    setWriting(next);
    selector.setValue(next.kind === "edit" ? { kind: "edit", noteId: next.note.id } : next);
  };
  const hasWriting = (stored: WritingSelector) => readDraft(stored.kind === "edit" ? `note:${stored.noteId}` : `note-new:${workspaceId}:new:${stored.beside ?? stored.parentId ?? "root"}`, (v): v is Record<string, unknown> => !!v && typeof v === "object" && "text" in v) !== null;
  const closeWriting = () => {
    ++intent.current;
    focusAfterRender.current = "trigger";
    if (selector.value && !hasWriting(selector.value)) selector.clear();
    setWriting(null);
  };
  const resume = async () => {
    const stored = selector.value;
    if (!stored) return;
    if (!hasWriting(stored)) { selector.clear(); return; }
    setResumeError(null);
    const token = ++intent.current;
    const trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    try {
      if (stored.kind === "new") {
        writingTrigger.current = trigger; focusAfterRender.current = "editor"; setWriting(stored);
      }
      else {
        const note = await getNote(stored.noteId);
        if (token === intent.current && note.workspace_id === workspaceId) {
          writingTrigger.current = trigger; focusAfterRender.current = "editor"; setWriting({ kind: "edit", note });
        }
      }
    } catch { if (token === intent.current) setResumeError("Couldn't reopen the draft's note. Your local writing is still saved."); }
  };
  useEffect(() => { let active = true; const token = intent.current;
    const stored = selector.value;
    if (stored && !hasWriting(stored)) { selector.clear(); return; }
    if (stored?.kind === "new") setWriting(stored);
    else if (stored?.kind === "edit") void getNote(stored.noteId).then((note) => { if (active && token === intent.current && note.workspace_id === workspaceId) setWriting({ kind: "edit", note }); }).catch(() => { if (active && token === intent.current) setResumeError("Couldn't reopen the draft's note. Your local writing is still saved."); });
    return () => { active = false; ++intent.current; };
  // Restore the workspace selector once on mount. Navigation within the studio remains explicit.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);
  const applyWriting = (operation: LibraryOperation) => library.apply(operation.type === "create_note" && writing?.kind === "new" ? { ...operation, against: writing.against ?? [] } : operation);

  const saved = (result: LibraryResult) => {
    ++intent.current;
    selector.clear();
    setWriting(null);
    setVersion((v) => v + 1);
    onOpen(result.id);
  };
  const open = (id: string) => { ++intent.current; setWriting(null); onOpen(id); };

  const reader = noteId && <NoteReader noteId={noteId} version={version} focusOnOpen={!writing} compact={writing?.kind === "new" && writing.beside === noteId}
    onEdit={(note) => startWriting({ kind: "edit", note })}
    onWriteBeside={(guide) => startWriting({ kind: "new", parentId: guide.parent_id, title: `Notes on ${guide.title}`, beside: guide.id, against: [{ kind: guide.kind, id: guide.id, revision: guide.revision, title: guide.title }] })} />;

  const emptyLibrary = library.tree?.nodes.length === 0 && !library.error;
  const emptyMaterial = emptyLibrary && sourceState === "empty";
  return <div className={`studio${writing || noteId ? " studio-working" : ""}`}>
    <div className="studio-index">
      <div className="studio-tools-heading"><h2>{showSources ? "Workspace material" : "Your library"}</h2><p className="muted">{showSources ? "Sources to learn from. Notes to make it yours." : "Your notes and study guides, in one place."}</p>
        {showSources && <Button type="button" variant="primary" hidden={!!writing || !!noteId} disabled={sourceState === "loading" || sourceState === "error"} onClick={() => setSourceReveal(n => n + 1)}><Icon name="plus" size={18} />Add material</Button>}
      </div>
      {!writing && selector.value && <Button type="button" variant="outline" onClick={() => void resume()}>Resume draft</Button>}
      {resumeError && <Notice notice={{ message: resumeError, action: { label: "Retry", run: () => void resume() } }} />}
      {selector.status === "unavailable" && <p role="status" className="muted">Draft recovery is unavailable after closing this browser.</p>}
      {library.error && <Notice notice={{ message: library.error.message, action: { label: "Retry", run: () => void library.reload() } }} />}
      {!library.tree && !library.error && <Loading />}
      {library.tree && <LibraryBrowser tree={library.tree} selectedId={noteId} apply={library.apply} onOpen={open}
        onNewNote={(parentId) => startWriting({ kind: "new", parentId, title: "Untitled note", beside: null })} />}
      <MaterialSearch key={workspaceId} workspaceId={workspaceId} />
      <StudyGuideForm key={`guide:${workspaceId}`} workspaceId={workspaceId} noteId={noteId} onReady={() => { void library.reload(); setVersion(v => v + 1); }} />
      {showSources && <SourcesView workspaceId={workspaceId} revealRequest={sourceReveal} onCollectionState={setSourceState} />}
    </div>
    <div ref={mainPane} className={`studio-main${writing?.kind === "new" && writing.beside ? " is-paired" : ""}`}>
      {writing?.kind === "edit" && <NoteEditor key={writing.note.revision} target={{ kind: "edit", note: writing.note }} apply={applyWriting} workspaceId={workspaceId} onSaved={saved} onCancel={closeWriting} />}
      {writing?.kind === "new" && <>
        {writing.beside && reader}
        <NoteEditor key={`new:${writing.beside ?? writing.parentId ?? "root"}`} draftIdentity={`new:${writing.beside ?? writing.parentId ?? "root"}`} target={{ kind: "new", parentId: writing.parentId, title: writing.title }} apply={applyWriting} workspaceId={workspaceId} onSaved={saved} onCancel={closeWriting} />
      </>}
      {!writing && (reader || (showSources && emptyMaterial ? <div className="material-welcome">
        <span className="material-welcome-icon"><Icon name="library" size={32} /></span>
        <h2>Start with material or a note</h2><p>Add a source you want to understand, or choose New note to write in your own words.</p>
        <p className="muted">Once your material is here, you can turn it into a study guide or practise what you learned.</p>
      </div> : !showSources && emptyLibrary ? <div className="material-welcome">
        <span className="material-welcome-icon"><Icon name="pen" size={32} /></span>
        <h2>Your library starts with a note</h2><p>Choose New note to capture an explanation, question or idea in your own words.</p>
        <Link className="button button-outline" to={paths.view(workspaceId, "material")}>Add material in this workspace</Link>
      </div> : <EmptyState title="Open something to read">
        Pick a study guide or one of your notes from the list. Choose New note to start writing.
      </EmptyState>))}
    </div>
  </div>;
}
