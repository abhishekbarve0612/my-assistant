import { useState } from "react";
import { ApiError, decideRecall, recordRecall } from "../../api/client";
import type { RecallItem } from "../../api/contracts";
import { Button } from "../../ui/Button";

/** One recall question. The answer stays hidden until asked for; the owner says how it went. */
export function RecallCard({ item, onChange }: { item: RecallItem; onChange?: (item: RecallItem) => void }) {
  const [shown, setShown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (change: () => Promise<RecallItem>, message: (next: RecallItem) => string) => {
    setBusy(true); setError(null);
    try { const next = await change(); setResult(message(next)); onChange?.(next); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Try again."); }
    finally { setBusy(false); }
  };

  return <article className="card recall" aria-label={item.question}>
    <p className="eyebrow">{item.state === "proposed" ? "Proposed recall question" : "Recall"}</p>
    <h3>{item.question}</h3>
    {item.state === "proposed" && !result && <div className="card-actions">
      <Button type="button" variant="outline" disabled={busy} onClick={() => void run(() => decideRecall(item.id, "accept"), () => "Added to your recall questions.")}>Keep it</Button>
      <Button type="button" disabled={busy} onClick={() => void run(() => decideRecall(item.id, "dismiss"), () => "Left out.")}>Not for me</Button>
    </div>}
    {item.state === "active" && !result && <>
      {shown
        ? <p className="recall-answer">{item.answer_hint}</p>
        : <Button type="button" variant="outline" onClick={() => setShown(true)}>Show the answer</Button>}
      {shown && <div className="card-actions">
        <Button type="button" variant="primary" disabled={busy} onClick={() => void run(() => recordRecall(item.id, true), (next) => `Nice. It comes back in ${next.interval_days} days.`)}>I remembered</Button>
        <Button type="button" disabled={busy} onClick={() => void run(() => recordRecall(item.id, false), () => "It comes back tomorrow.")}>Not yet</Button>
      </div>}
    </>}
    {result && <p className="muted" role="status">{result}</p>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}
