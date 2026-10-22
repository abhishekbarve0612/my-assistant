import type { Bookmark, Workspace } from "../../api/contracts";
import { Link, paths } from "../../router";
import { MaterialRefLink } from "../sources/MaterialRefLink";

/** Where a workspace was left: the next step first, then what was settled and what was hard. */
export function ResumeCard({ workspace, bookmark }: { workspace: Workspace; bookmark: Bookmark }) {
  return <article className="card resume" aria-label={`Resume ${workspace.title}`}>
    <p className="eyebrow">{workspace.title}</p>
    <p className="resume-next">{bookmark.next_step}</p>
    {bookmark.difficulty && <p className="muted">Last time, the hard part was {lowerFirst(bookmark.difficulty)}.</p>}
    {bookmark.resolved.length > 0 && <p className="muted">Settled: {bookmark.resolved.join("; ")}.</p>}
    {bookmark.refs.length > 0 && <p className="ref-row">{bookmark.refs.map((ref) => <MaterialRefLink key={`${ref.kind}:${ref.id}:${ref.location_id ?? ""}`} value={ref} />)}</p>}
    <Link className="button button-outline" to={paths.workspace(workspace.id)}>Continue in {workspace.title}</Link>
  </article>;
}

const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);
