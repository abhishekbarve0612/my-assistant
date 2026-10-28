import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getReturnBrief } from "../../api/client";
import type { ReturnBriefData } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

/**
 * Coming back after a break: where he left off, what he parked, what's due, and anything
 * prepared meanwhile, in a few lines. It shows once per visit and can be closed.
 */
export function ReturnBrief({ workspaceId }: { workspaceId: string }) {
  return <ReturnBriefForWorkspace key={workspaceId} workspaceId={workspaceId} />;
}
function ReturnBriefForWorkspace({ workspaceId }: { workspaceId: string }) {
  const [brief, setBrief] = useState<ReturnBriefData | null>(null);
  const [closed, setClosed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const live = useRef(true); const sequence = useRef(0);
  const load = useCallback(async () => {
    const request = ++sequence.current; setLoading(true); setNotice(null);
    try { const found = await getReturnBrief(workspaceId); if (live.current && request === sequence.current) setBrief(found); }
    catch (error) { if (live.current && request === sequence.current) setNotice({message:error instanceof ApiError ? error.message : "Couldn't load your return brief. Your workspace is still available.",action:{label:"Retry return brief",run:() => void load()}}); }
    finally { if (live.current && request === sequence.current) setLoading(false); }
  }, [workspaceId]);
  useEffect(() => { live.current = true; void load(); return () => {live.current = false; sequence.current++;}; }, [load]);
  if (closed || (!brief && !notice && !loading)) return null;
  if (!brief) return <section className="return-brief" aria-label="Return brief"><Notice notice={notice}/>{loading && <Loading label="Loading return brief…"/>}<Button type="button" onClick={() => setClosed(true)}>Close</Button></section>;

  const empty = !brief.next_step && !brief.intentions.length && !brief.parked_count && !brief.recall_due && !brief.upcoming.length && !brief.prepared.length;
  // "Welcome back" with nothing under it is noise; show it only when there is something to say.
  if (empty && !notice) return null;
  const away = brief.away_days >= 1 ? `${brief.away_days} day${brief.away_days === 1 ? "" : "s"}` : "a while";
  return <section className="return-brief" aria-label="Welcome back">
    <Notice notice={notice}/>
    {notice && <p className="muted">Showing the last loaded return brief.</p>}
    {loading && <Loading label="Refreshing return brief…"/>}
    <p><strong>Welcome back.</strong> It's been {away} since you worked here.</p>
    <ul className="plain-list">
      {brief.next_step && <li>Where you left off: {brief.next_step}</li>}
      {brief.intentions.map((i) => <li key={i.thread_title + i.text}>Last aim in {i.thread_title}: {i.text} ({i.status_text})</li>)}
      {brief.parked_count > 0 && <li>Parked: {brief.parked.map((p) => p.text).join("; ")}{brief.parked_count > brief.parked.length ? ` and ${brief.parked_count - brief.parked.length} more` : ""}</li>}
      {brief.recall_due > 0 && <li><Link to={paths.view(workspaceId, "practice")}>{brief.recall_due} recall question{brief.recall_due === 1 ? "" : "s"} due</Link></li>}
      {brief.upcoming.length > 0 && <li>Coming up: {brief.upcoming.map((a) => a.title).join("; ")}</li>}
      {brief.prepared.map((p) => <li key={p.id}>Prepared for you: {p.kind === "exercise" ? `an exercise on ${p.target_label}` : `${p.result.title} from your library`}</li>)}
    </ul>
    <Button type="button" variant="outline" disabled={loading} onClick={() => void load()}>Refresh return brief</Button>
    <Button type="button" onClick={() => setClosed(true)}>Close</Button>
  </section>;
}
