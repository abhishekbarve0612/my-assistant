import { useState } from "react";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { Link, navigate, useSearch } from "../../router";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { NotesFlow } from "./NotesFlow";

export function NotesView({ data }: { data: ShellData }) {
  const search = useSearch();
  const requested = new URLSearchParams(search).get("workspace");
  const [chosen, setChosen] = useState<string | null>(requested);
  const workspaceId = data.workspaces?.find(w => w.id === (requested || chosen))?.id ?? data.workspaces?.[0]?.id;
  return <section className="page notes-page">
    <header className="notes-page-heading"><div><h1>Notes</h1><p>Turn material or a question into an explanation you can keep.</p></div>
      <Link className="button button-outline" to="/library">Open Library</Link></header>
    {data.workspaces === null ? data.workspacesError
      ? <Notice notice={{ message: data.workspacesError, action: { label: "Retry workspaces", run: () => void data.reloadWorkspaces() } }} />
      : <Loading label="Loading workspaces…" />
      : !workspaceId ? <EmptyState title="Choose a home for your articles" action={<Link className="button button-primary" to="/workspaces">Create a workspace</Link>}>Sources and articles are saved together in a workspace.</EmptyState>
      : <><div className="notes-workspace-picker"><Field label="Save in workspace"><select value={workspaceId} onChange={e => { setChosen(e.target.value); navigate(`/notes?workspace=${encodeURIComponent(e.target.value)}`); }}>
        {data.workspaces.map(w => <option key={w.id} value={w.id}>{w.title}</option>)}
      </select></Field><p className="muted">Your unfinished request stays with this workspace.</p></div>
        <NotesFlow key={workspaceId} workspaceId={workspaceId} /></>}
  </section>;
}
