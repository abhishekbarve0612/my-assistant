import { useState } from "react";
import { ApiError, transitionAction } from "../../api/client";
import type { Action } from "../../api/contracts";
import { Link } from "../../router";
import { Button } from "../../ui/Button";

const KIND = { suggestion: "Suggestion", commitment: "Commitment", open_question: "Open question", todo: "To-do" } as const;

/**
 * Work the assistant proposed in this reply. It stays a suggestion until the owner accepts it;
 * accepted work then shows in Today and Practice.
 */
export function ActionCard({ action, onChange }: { action: Action; onChange: (action: Action) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const decide = async (state: "accepted" | "dropped") => {
    setBusy(state); setError(null);
    try { onChange(await transitionAction(action, state)); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(null); }
  };
  return <article className="card action-card" aria-label={action.title}>
    <p className="eyebrow">{KIND[action.kind]}{action.minutes ? ` · about ${action.minutes} min` : ""}</p>
    <h3>{action.title}</h3>
    {action.reason && <p className="card-reason">{action.reason}</p>}
    {action.finish_condition && <p className="muted">Done when: {action.finish_condition}</p>}
    {action.state === "suggested"
      ? <div className="card-actions">
        <Button type="button" variant="primary" busy={busy === "accepted"} disabled={busy !== null} onClick={() => void decide("accepted")}>Accept</Button>
        <Button type="button" disabled={busy !== null} onClick={() => void decide("dropped")}>Not now</Button>
      </div>
      : <p className="muted" role="status">{action.state === "dropped" ? "Not now." : <>Accepted. It's on <Link to="/today">Today</Link>.</>}</p>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}
