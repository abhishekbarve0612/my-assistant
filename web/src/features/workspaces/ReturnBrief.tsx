import { useEffect, useState } from "react";
import { getReturnBrief } from "../../api/client";
import type { ReturnBriefData } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";

/**
 * Coming back after a break: where he left off, what he parked, what's due, and anything
 * prepared meanwhile, in a few lines. It shows once per visit and can be closed.
 */
export function ReturnBrief({ workspaceId }: { workspaceId: string }) {
  const [brief, setBrief] = useState<ReturnBriefData | null>(null);
  const [closed, setClosed] = useState(false);
  useEffect(() => {
    let live = true;
    getReturnBrief(workspaceId).then((found) => { if (live) setBrief(found); }, () => undefined);
    return () => { live = false; };
  }, [workspaceId]);
  if (!brief || closed) return null;

  const away = brief.away_days >= 1 ? `${brief.away_days} day${brief.away_days === 1 ? "" : "s"}` : "a while";
  return <section className="return-brief" aria-label="Welcome back">
    <p><strong>Welcome back.</strong> It's been {away} since you worked here.</p>
    <ul className="plain-list">
      {brief.next_step && <li>Where you left off: {brief.next_step}</li>}
      {brief.intentions.map((i) => <li key={i.thread_title + i.text}>Last aim in {i.thread_title}: {i.text} ({i.status_text})</li>)}
      {brief.parked_count > 0 && <li>Parked: {brief.parked.map((p) => p.text).join("; ")}{brief.parked_count > brief.parked.length ? ` and ${brief.parked_count - brief.parked.length} more` : ""}</li>}
      {brief.recall_due > 0 && <li><Link to={paths.view(workspaceId, "practice")}>{brief.recall_due} recall question{brief.recall_due === 1 ? "" : "s"} due</Link></li>}
      {brief.upcoming.length > 0 && <li>Coming up: {brief.upcoming.map((a) => a.title).join("; ")}</li>}
      {brief.prepared.map((p) => <li key={p.id}>Prepared for you: {p.kind === "exercise" ? `an exercise on ${p.target_label}` : `${p.result.title} from your library`}</li>)}
    </ul>
    <Button type="button" onClick={() => setClosed(true)}>Close</Button>
  </section>;
}
