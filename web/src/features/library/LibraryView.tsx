import { useEffect, useState } from "react";
import { getNote } from "../../api/client";
import { navigate, paths, type Route } from "../../router";
import { EmptyState, Loading } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { LibraryStudio } from "./LibraryStudio";

/** The Library area: one workspace's library at a time, addressed by stable note links. */
export function LibraryView({ route, data }: { route: Extract<Route, { area: "library" }>; data: ShellData }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const [noteWorkspace, setNoteWorkspace] = useState<{ noteId: string; workspaceId: string | null } | null>(null);

  // A note link names only the note; its workspace comes from the note itself.
  useEffect(() => {
    if (!route.noteId || noteWorkspace?.noteId === route.noteId) return;
    let live = true;
    getNote(route.noteId).then(
      (note) => { if (live) { setNoteWorkspace({ noteId: note.id, workspaceId: note.workspace_id }); setChosen(note.workspace_id); } },
      () => { if (live) setNoteWorkspace({ noteId: route.noteId!, workspaceId: null }); },
    );
    return () => { live = false; };
  }, [route.noteId, noteWorkspace]);

  if (data.workspaces === null) return <section className="page"><Loading /></section>;
  if (data.workspaces.length === 0) {
    return <section className="page"><h1>Library</h1><EmptyState title="No library yet">Each workspace has its own library. Create a workspace first.</EmptyState></section>;
  }
  if (route.noteId && noteWorkspace?.noteId !== route.noteId) return <section className="page"><Loading label="Opening the note…" /></section>;
  const workspaceId = chosen && data.workspaces.some((w) => w.id === chosen) ? chosen : data.workspaces[0].id;

  return <section className="library-page">
    <header className="workspace-header">
      <h1>Library</h1>
      {data.workspaces.length > 1 && <div className="field inline">
        <label htmlFor="library-workspace">Workspace</label>
        <select id="library-workspace" value={workspaceId} onChange={(e) => { setChosen(e.target.value); navigate("/library"); }}>
          {data.workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
        </select>
      </div>}
    </header>
    <LibraryStudio key={workspaceId} workspaceId={workspaceId} noteId={route.noteId} onOpen={(id) => navigate(paths.note(id))} />
  </section>;
}
