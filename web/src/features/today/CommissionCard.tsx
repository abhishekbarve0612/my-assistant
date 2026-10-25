import { useState } from "react";
import { ApiError, shrinkAction, transitionAction } from "../../api/client";
import type { Action } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { addDays, useOwnerTime } from "./useLocalDate";
import { DebriefTaskDestination } from "../debrief/DebriefTaskDestination";

const STATE_LABEL: Record<Action["state"], string> = {
  suggested: "Suggested",
  accepted: "Planned",
  in_progress: "In progress",
  completed: "Done",
  deferred: "Moved",
  dropped: "Dropped",
};

/**
 * One piece of accepted work: why it matters, the effort, what "done" means, and a smaller
 * version. Moving it or dropping it is as easy to find as finishing it, and nothing here
 * counts as evidence of skill.
 */
export function CommissionCard({ action, onChange, onShrunk, compact = false }: {
  action: Action;
  onChange: (action: Action) => void;
  /** Called after the smaller version is swapped in, so the owner of the plan can save a revision. */
  onShrunk?: (action: Action) => void | Promise<void>;
  compact?: boolean;
}) {
  const clock = useOwnerTime();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const open = action.state === "accepted" || action.state === "in_progress";

  const run = async (key: string, change: () => Promise<Action>, after?: (next: Action) => void | Promise<void>) => {
    setBusy(key); setError(null);
    try {
      const next = await change();
      onChange(next);
      await after?.(next);
    } catch (failure) {
      setError(failure instanceof ApiError && failure.code === "stale_revision"
        ? "This changed somewhere else. Refresh to see the latest."
        : failure instanceof Error ? failure.message : "Couldn't save that. Try again.");
    } finally { setBusy(null); }
  };

  const label = action.state === "deferred" && action.deferred_until ? `Moved to ${friendlyDate(action.deferred_until, clock.today)}` : STATE_LABEL[action.state];
  const acceptSmaller = async () => {
    const accepted = await transitionAction(action, "accepted");
    onChange(accepted);
    try { return await shrinkAction(accepted); }
    catch { throw new Error("The task was accepted at its original size, but the smaller version couldn't be saved. Refresh the plan before changing it again."); }
  };

  return <article className={`card commission is-${action.state}`} aria-label={action.title}>
    <div className="commission-head">
      <h3>{action.title}</h3>
      <span className={`state-label state-${action.state}`}>{label}</span>
    </div>
    {!compact && action.reason && <p className="card-reason"><strong>Why:</strong> {action.reason}</p>}
    <dl className="commission-facts">
      <div><dt>Effort</dt><dd>About {action.minutes} min</dd></div>
      {action.finish_condition && <div><dt>Done when</dt><dd>{action.finish_condition}</dd></div>}
      {action.smaller_version && (open || action.state === "suggested") && <div><dt>Smaller version</dt><dd>{action.smaller_version}{action.smaller_minutes ? ` (${action.smaller_minutes} min)` : ""}</dd></div>}
    </dl>
    {action.refs.some((r) => !r.unavailable && ["dsa_problem", "interview_question", "misconception", "recall_item", "lab", "note"].includes(r.kind)) && <div className="card-actions"><DebriefTaskDestination task={{ workspace_id: action.workspace_id, refs: action.refs.filter((r) => !r.unavailable) }} /></div>}
    {action.state === "suggested" && <div className="card-actions">
      <Button variant="primary" busy={busy === "accept"} disabled={busy !== null} onClick={() => void run("accept", () => transitionAction(action, "accepted"))}>Accept</Button>
      {action.smaller_version && <Button busy={busy === "shrink"} disabled={busy !== null} onClick={() => void run("shrink", acceptSmaller, onShrunk)}>Accept smaller version</Button>}
      <Button busy={busy === "drop"} disabled={busy !== null} onClick={() => void run("drop", () => transitionAction(action, "dropped"))}>Not now</Button>
    </div>}
    {open && <div className="card-actions">
      {action.state === "accepted" && <Button type="button" variant="outline" busy={busy === "start"} disabled={busy !== null} onClick={() => void run("start", () => transitionAction(action, "in_progress"))}>Start</Button>}
      <Button type="button" variant="primary" busy={busy === "done"} disabled={busy !== null} onClick={() => void run("done", () => transitionAction(action, "completed"))}>Done</Button>
      {action.smaller_version && <Button type="button" busy={busy === "shrink"} disabled={busy !== null} onClick={() => void run("shrink", () => shrinkAction(action), onShrunk)}>Do the smaller version</Button>}
      <Button type="button" busy={busy === "defer"} disabled={busy !== null || !clock.today} onClick={() => clock.today && void run("defer", () => transitionAction(action, "deferred", undefined, addDays(clock.today!, 1)))}>Not today</Button>
      <Button type="button" busy={busy === "drop"} disabled={busy !== null} onClick={() => void run("drop", () => transitionAction(action, "dropped"))}>Drop</Button>
    </div>}
    {action.state === "deferred" && <div className="card-actions">
      <Button type="button" variant="outline" busy={busy === "back"} disabled={busy !== null} onClick={() => void run("back", () => transitionAction(action, "accepted"))}>Bring it back</Button>
    </div>}
    {error && <p className="field-error" role="alert">{error}</p>}
    {clock.error && <p className="muted">Moving to tomorrow needs your timezone. <Button onClick={clock.reload}>Retry timezone</Button></p>}
  </article>;
}

export function friendlyDate(date: string, today: string | null = null): string {
  if (date === today) return "today";
  if (today && date === addDays(today, 1)) return "tomorrow";
  const [y, m, d] = date.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" }).format(new Date(y, m - 1, d));
}
