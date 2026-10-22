import { useState } from "react";
import type { LibraryResult, Note } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { SourcesView } from "../sources/SourcesView";
import { LibraryBrowser } from "./LibraryBrowser";
import { NoteEditor } from "./NoteEditor";
import { NoteReader } from "./NoteReader";
import { useLibrary } from "./useLibrary";

type Writing =
  | { kind: "edit"; note: Note }
  | { kind: "new"; parentId: string | null; title: string; beside: string | null };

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

  const saved = (result: LibraryResult) => {
    setWriting(null);
    setVersion((v) => v + 1);
    onOpen(result.id);
  };
  const open = (id: string) => { setWriting(null); onOpen(id); };

  const reader = noteId && <NoteReader noteId={noteId} version={version} compact={writing?.kind === "new" && writing.beside === noteId}
    onEdit={(note) => setWriting({ kind: "edit", note })}
    onWriteBeside={(guide) => setWriting({ kind: "new", parentId: guide.parent_id, title: `Notes on ${guide.title}`, beside: guide.id })} />;

  return <div className="studio">
    <div className="studio-index">
      {library.error && <Notice notice={{ message: library.error.message, action: { label: "Retry", run: () => void library.reload() } }} />}
      {!library.tree && !library.error && <Loading />}
      {library.tree && <LibraryBrowser tree={library.tree} selectedId={noteId} apply={library.apply} onOpen={open}
        onNewNote={(parentId) => setWriting({ kind: "new", parentId, title: "Untitled note", beside: null })} />}
      {showSources && <SourcesView workspaceId={workspaceId} />}
    </div>
    <div className={`studio-main${writing?.kind === "new" && writing.beside ? " is-paired" : ""}`}>
      {writing?.kind === "edit" && <NoteEditor key={writing.note.revision} target={{ kind: "edit", note: writing.note }} apply={library.apply} onSaved={saved} onCancel={() => setWriting(null)} />}
      {writing?.kind === "new" && <>
        {writing.beside && reader}
        <NoteEditor target={{ kind: "new", parentId: writing.parentId, title: writing.title }} apply={library.apply} onSaved={saved} onCancel={() => setWriting(null)} />
      </>}
      {!writing && (reader || <EmptyState title="Open something to read"
        action={<Button type="button" variant="outline" onClick={() => setWriting({ kind: "new", parentId: null, title: "Untitled note", beside: null })}>Write a note</Button>}>
        Pick a study guide or one of your notes from the list.
      </EmptyState>)}
    </div>
  </div>;
}
