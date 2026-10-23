import { useId, useState } from "react";
import { changeAction, shrinkAction } from "../../api/activity";
import type { Action } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { useOperation } from "./useOperation";
const labels: Record<Action["state"], string> = { suggested: "Suggested", accepted: "Accepted", in_progress: "In progress", completed: "Completed", deferred: "Deferred", dropped: "Dropped" };
export function ActionCard({ action, onChange, onRefresh, context }: { action: Action; onChange: (action: Action) => void; onRefresh?: () => void; context?: string }) {
  const titleId = useId(); const op = useOperation();
  const [deferring, setDeferring] = useState(false); const [date, setDate] = useState("");
  const terminal = action.state === "completed" || action.state === "dropped";
  const transition = (state: Action["state"], deferred?: string) => op.run(`${action.revision}:${state}:${deferred ?? ""}`, async id => { onChange(await changeAction(action, state, id, deferred)); setDeferring(false); });
  return <article className="card activity-card" aria-labelledby={titleId}>
    <p className="eyebrow">{action.personal ? "Personal" : "Learning"}{context ? ` · ${context}` : ""} · <span>{labels[action.state]}</span></p>
    <h3 id={titleId}>{action.title}</h3>
    <p>{action.minutes} min{action.due_at ? ` · Due ${new Date(action.due_at).toLocaleString()}` : ""}</p>
    {action.reason && <p className="muted">Why: {action.reason}</p>}
    {action.finish_condition && <p><strong>Done when:</strong> {action.finish_condition}</p>}
    {action.state === "completed" && <p className="muted">Marked complete by you. This does not verify skill or execution.</p>}
    {action.state === "deferred" && <p className="muted">Resume {action.deferred_until ?? "when you choose"}. No automatic commitment.</p>}
    {!terminal && <fieldset className="activity-controls" disabled={op.busy}><legend className="sr-only">Change {action.title}</legend>
      <div className="card-actions">
        {(action.state === "suggested" || action.state === "deferred") && <Button variant="primary" onClick={() => void transition("accepted")}>{action.state === "deferred" ? "Resume" : "Accept"}</Button>}
        {action.state === "accepted" && <Button variant="outline" onClick={() => void transition("in_progress")}>Start</Button>}
        {(action.state === "accepted" || action.state === "in_progress") && <><Button variant="primary" onClick={() => void transition("completed")}>Mark complete</Button><Button onClick={() => setDeferring(!deferring)}>Defer</Button></>}
        {action.smaller_version && <Button variant="outline" onClick={() => void op.run(`${action.revision}:shrink`, async id => { onChange(await shrinkAction(action, id)); })}>Use smaller version: {action.smaller_version}</Button>}
        <Button onClick={() => void transition("dropped")}>Drop</Button>
      </div>
      {deferring && <form className="inline-form" onSubmit={e => { e.preventDefault(); if (date) void transition("deferred", date); }}>
        <Field label="Resume on"><input type="date" required value={date} onChange={e => setDate(e.target.value)} /></Field>
        <Button type="submit" variant="outline" disabled={!date}>Confirm defer</Button><Button onClick={() => setDeferring(false)}>Cancel</Button>
      </form>}
    </fieldset>}
    <Notice notice={op.error ? { message: op.error, ...(onRefresh ? { action: { label: "Refresh", run: onRefresh } } : {}) } : null} />
  </article>;
}
