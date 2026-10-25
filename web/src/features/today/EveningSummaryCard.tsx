import { useEffect, useRef, useState } from "react";
import { ApiError, dismissEveningSummary, getEveningSummary } from "../../api/client";
import type { EveningSummary, SummaryAction } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

/**
 * The evening look back: what got done, what moved, and where tomorrow starts. It shows only
 * what happened; it never counts streaks or lists what was missed.
 */
export function EveningSummaryCard() {
  const [summary, setSummary] = useState<EveningSummary | null>(null);
  const live = useRef(true);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    live.current = true;
    getEveningSummary().then((found) => { if (live.current) setSummary(found); }).catch((failure) => { if (live.current) setError(failure instanceof ApiError ? failure.message : "Couldn’t load the evening summary. The rest of Today is still available."); });
    return () => { live.current = false; };
  }, []);

  const refresh = async () => {
    if (busy) return; setBusy(true); setError(null); setStatus("");
    try { const found = await getEveningSummary(); if (live.current) { setSummary(found); setStatus("Evening summary refreshed."); } }
    catch (failure) { if (live.current) setError(failure instanceof ApiError ? failure.message : summary ? "Couldn’t refresh the summary. The last loaded record is still shown." : "Couldn’t load the evening summary. The rest of Today is still available."); }
    finally { if (live.current) setBusy(false); }
  };
  if (!summary) return error || busy ? <section className="evening-summary" aria-label="Evening summary">
    <Notice notice={error ? { message: error, ...(!busy ? {action: {label: "Retry evening summary", run: () => void refresh()}} : {}) } : null} />
    {busy && <p className="muted" role="status">Loading evening summary…</p>}
  </section> : null;
  if (summary.dismissed || !summary.workspaces.length) return null;

  const close = async () => {
    if (busy) return; setBusy(true); setError(null);
    try { await dismissEveningSummary(summary.local_date); if (live.current) setSummary(null); }
    catch (failure) { if (live.current) setError(failure instanceof ApiError ? failure.message : "Couldn't close the summary."); }
    finally { if (live.current) setBusy(false); }
  };

  return <section className="card evening-summary" aria-labelledby="evening-summary-heading">
    <div className="card-head">
      <h2 id="evening-summary-heading">This evening</h2>
      <Button type="button" disabled={busy} onClick={() => void close()}>Got it</Button>
    </div>
    {summary.note && <p className="summary-note">{summary.note}</p>}
    <Button type="button" variant="outline" busy={busy} onClick={() => void refresh()}>Refresh evening summary</Button>
    <p className="save-status" role="status">{status}</p>
    {summary.workspaces.map((workspace) => <div key={workspace.workspace_id} className="evening-workspace" aria-label={workspace.workspace_title}>
      {summary.workspaces.length > 1 && <h3>{workspace.workspace_title}</h3>}
      <Line label="Done" actions={workspace.done} />
      <Line label="Moved" actions={workspace.moved} />
      {workspace.next && <p><strong>Tomorrow, start with:</strong> {workspace.next.title} ({workspace.next.minutes} min)</p>}
    </div>)}
    {error && <p className="field-error" role="alert">{error}</p>}
  </section>;
}

function Line({ label, actions }: { label: string; actions: SummaryAction[] }) {
  if (!actions.length) return null;
  return <p><strong>{label}:</strong> {actions.map((a) => a.title).join(", ")}</p>;
}
