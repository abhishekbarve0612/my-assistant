import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, dismissPrepared, listPrepared } from "../../api/client";
import type { Prepared } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { MaterialRefLink } from "../sources/MaterialRefLink";

/**
 * Quiet cards: things prepared in the background for an active goal with work coming up.
 * They don't count toward the inbox badge, and dismissing one just hides it.
 */
export function PreparedCards({ workspaceId, compact }: { workspaceId?: string; compact?: boolean }) {
  return <PreparedCardsForWorkspace key={workspaceId ?? "all"} workspaceId={workspaceId} compact={compact} />;
}
function PreparedCardsForWorkspace({ workspaceId, compact }: { workspaceId?: string; compact?: boolean }) {
  const [items, setItems] = useState<Prepared[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const live = useRef(true); const sequence = useRef(0);
  const load = useCallback(async () => {
    const request = ++sequence.current; setLoading(true); setNotice(null);
    try { const found = await listPrepared(workspaceId); if (live.current && request === sequence.current) setItems(found); }
    catch (error) { if (live.current && request === sequence.current) setNotice({message: error instanceof ApiError ? error.message : "Couldn't load prepared items. The rest of your work is still available.", action: {label:"Retry prepared items", run: () => void load()}}); }
    finally { if (live.current && request === sequence.current) setLoading(false); }
  }, [workspaceId]);
  useEffect(() => { live.current = true; void load(); return () => {live.current = false; sequence.current++;}; }, [load]);
  const dismiss = async (id: string) => {
    if (busy || loading) return; setBusy(id); setNotice(null); setStatus("");
    try { await dismissPrepared(id); if (live.current) { setItems(current => current?.filter(item => item.id !== id) ?? null); setStatus("Prepared item dismissed."); } }
    catch (error) { if (live.current) setNotice({message:error instanceof ApiError ? error.message : "Couldn't confirm dismissal. The item is still shown.",action:{label:"Retry dismissal",run:() => void dismiss(id)}}); }
    finally { if (live.current) setBusy(null); }
  };
  if (items === null && loading) return <Loading label="Loading prepared items…" />;
  if (items?.length === 0 && !notice && !status && !loading) return null;

  return <section className={`today-section prepared${compact ? " compact" : ""}`} aria-label="Prepared for you">
    <h3>Prepared for you</h3>
    <Notice notice={notice} />
    {loading && <Loading label="Loading prepared items…" />}
    {items !== null && notice && <p className="muted">Showing the last loaded prepared items.</p>}
    <p className="save-status" role="status">{status}</p>
    {!!items?.length && <Button type="button" variant="outline" disabled={loading || busy !== null} onClick={() => void load()}>Refresh prepared items</Button>}
    <ul className="card-list single">{items?.map((item) => <li key={item.id}>
      <article className="card prepared-card" aria-label={item.kind === "exercise" ? `Exercise: ${item.target_label}` : `Reference: ${item.result.title}`}>
        <p className="eyebrow">{item.goal_title ? `For ${item.goal_title}` : "For an active goal"}{item.action_title ? ` · ${item.action_title}` : ""}</p>
        {item.kind === "exercise"
          ? <p>An exercise is ready for a mistake that keeps coming back: <strong>{item.target_label}</strong></p>
          : <>
            <p>From your library: <strong>{item.result.title}</strong>{item.result.heading ? ` · ${item.result.heading}` : ""}</p>
            {item.result.excerpt && <p className="muted prepared-excerpt">{item.result.excerpt}</p>}
          </>}
        <div className="card-actions">
          <PreparedDestination item={item} />
          <Button type="button" busy={busy === item.id} disabled={busy !== null || loading} onClick={() => void dismiss(item.id)}>Dismiss</Button>
        </div>
      </article>
    </li>)}</ul>
  </section>;
}

function PreparedDestination({ item }: { item: Prepared }) {
  const result = item.result;
  if (item.kind === "exercise" && result.exercise_id) return <Link className="button button-outline" to={`${paths.view(item.workspace_id, "practice")}?exercise=${encodeURIComponent(result.exercise_id)}`}>Open practice</Link>;
  if (item.kind === "reference" && result.source_id && result.location_id && result.revision) return <MaterialRefLink value={{ kind: "source_location", id: result.source_id, location_id: result.location_id, revision: result.revision, label: "Open prepared reference" }} />;
  return <><p className="muted">{item.kind === "exercise" ? "The prepared exercise identity isn't available. You can browse this workspace's practice." : "The exact prepared reference isn't available. You can browse this workspace's material."}</p><Link className="button button-outline" to={paths.view(item.workspace_id, item.kind === "exercise" ? "practice" : "material")}>{item.kind === "exercise" ? "Browse practice" : "Open material"}</Link></>;
}
