import { useId, useState } from "react";
import { decideRecall, recordRecall } from "../../api/activity";
import type { RecallItem } from "../../api/activityTypes";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { useOperation } from "./useOperation";
export function RecallCard({ item, due, onChange }: { item: RecallItem; due?: boolean; onChange: (item: RecallItem) => void }) {
  const heading = useId(); const [reveal, setReveal] = useState(false); const op = useOperation();
  return <article className="card activity-card" aria-labelledby={heading}>
    <p className="eyebrow">Recall · {item.state === "proposed" ? "Suggested" : `Next review ${item.due_on}`}</p><h3 id={heading}>{item.question}</h3>
    {item.state === "proposed" && <p className="muted">Accept to schedule this question for tomorrow.</p>}
    {due && <><label className="field"><span>Your recall (optional, not saved)</span><textarea rows={2} /></label><Button onClick={() => setReveal(!reveal)}>{reveal ? "Hide hint" : "Show hint"}</Button>{reveal && <p>{item.answer_hint || "No hint saved. Compare with your original material."}</p>}</>}
    <div className="card-actions">
      {item.state === "proposed" && <><Button variant="primary" disabled={op.busy} onClick={() => void op.run("accept", async id => onChange(await decideRecall(item, "accept", id)))}>Accept recall</Button><Button disabled={op.busy} onClick={() => void op.run("dismiss", async id => onChange(await decideRecall(item, "dismiss", id)))}>Dismiss recall</Button></>}
      {due && item.state === "active" && <><Button variant="outline" disabled={op.busy} onClick={() => void op.run("passed", async id => onChange(await recordRecall(item, true, id)))}>Recalled it</Button><Button disabled={op.busy} onClick={() => void op.run("failed", async id => onChange(await recordRecall(item, false, id)))}>Review again tomorrow</Button></>}
    </div><Notice notice={op.error ? { message: op.error } : null} />
  </article>;
}
