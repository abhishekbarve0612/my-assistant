import { useEffect, useState } from "react";
import { ApiError, dismissEveningSummary, getEveningSummary } from "../../api/client";
import type { EveningSummary, SummaryAction } from "../../api/contracts";
import { Button } from "../../ui/Button";

/**
 * The evening look back: what got done, what moved, and where tomorrow starts. It shows only
 * what happened; it never counts streaks or lists what was missed.
 */
export function EveningSummaryCard() {
  const [summary, setSummary] = useState<EveningSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getEveningSummary().then((found) => { if (live) setSummary(found); }).catch(() => { /* Today works without it. */ });
    return () => { live = false; };
  }, []);

  if (!summary || summary.dismissed || !summary.workspaces.length) return null;

  const close = async () => {
    try { await dismissEveningSummary(summary.local_date); setSummary(null); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't close the summary."); }
  };

  return <section className="card evening-summary" aria-labelledby="evening-summary-heading">
    <div className="card-head">
      <h2 id="evening-summary-heading">This evening</h2>
      <Button type="button" onClick={() => void close()}>Got it</Button>
    </div>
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
