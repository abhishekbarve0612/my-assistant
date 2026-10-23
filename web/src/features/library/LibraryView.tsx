import { useEffect, useState } from "react";
import { ApiError, getNote } from "../../api/client";
import { Link, navigate, paths, type Route } from "../../router";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { LibraryStudio } from "./LibraryStudio";

/** The Library area: one workspace's library at a time, addressed by stable note links. */
export function LibraryView({ route, data }: { route: Extract<Route, { area: "library" }>; data: ShellData }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const [noteWorkspace, setNoteWorkspace] = useState<{ noteId: string; workspaceId: string | null } | null>(null);
  const [noteError, setNoteError] = useState<{ noteId: string; message: string } | null>(null);
  const [retry, setRetry] = useState(0);

  // A note link names only the note; its workspace comes from the note itself.
  useEffect(() => {
    if (!route.noteId) return;
    let live = true;
    const requestedId = route.noteId;
    setNoteWorkspace(null); setNoteError(null);
    getNote(route.noteId).then(
      (note) => { if (live) { setNoteWorkspace({ noteId: note.id, workspaceId: note.workspace_id }); setChosen(note.workspace_id); } },
      (error) => { if (live) setNoteError({ noteId: requestedId, message: error instanceof ApiError && error.code === "not_found"
        ? "This note isn't here. It may have been deleted, or the link is incorrect."
        : "Couldn't open this note. Your other notes are still available; retry this link." }); },
    );
    return () => { live = false; };
  }, [route.noteId, retry]);

  if (data.workspaces === null) return <section className="page"><h1>Library</h1>{data.workspacesError
    ? <Notice notice={{ message: data.workspacesError, action: { label: "Retry workspaces", run: () => void data.reloadWorkspaces() } }} />
    : <Loading label="Loading library workspaces…" />}</section>;
  if (route.noteId && noteError?.noteId === route.noteId) return <section className="page"><h1>Library</h1>
    <Notice notice={{ message: noteError.message, action: { label: "Retry note", run: () => setRetry((value) => value + 1) } }} />
    <Link className="button button-outline" to="/library">Browse library</Link>
  </section>;
  if (route.noteId && noteWorkspace?.noteId !== route.noteId) return <section className="page"><h1>Library</h1><Loading label="Opening the note…" /></section>;
  if (route.noteId && !data.workspaces.some((workspace) => workspace.id === noteWorkspace?.workspaceId)) return <section className="page"><h1>Library</h1>
    <EmptyState title="This note's workspace isn't available" action={<Link className="button button-outline" to="/library">Browse library</Link>}>Choose an available workspace to continue.</EmptyState>
  </section>;
  if (data.workspaces.length === 0) {
    return <section className="page"><h1>Library</h1><EmptyState title="No library yet">Each workspace has its own library. Create a workspace first.</EmptyState></section>;
  }
  const workspaceId = route.noteId && noteWorkspace?.workspaceId ? noteWorkspace.workspaceId
    : chosen && data.workspaces.some((w) => w.id === chosen) ? chosen : data.workspaces[0].id;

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
