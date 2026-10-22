import { useId, useState } from "react";
import { ApiError, decideRecall, recallControl, recordRecall, requestExercise } from "../../api/client";
import type { Exercise, RecallItem, RecallResult } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { ExerciseCard } from "../practice/ExerciseCard";

const comesBack = (days: number) => (days === 1 ? "It comes back tomorrow." : `It comes back in ${days} days.`);

/**
 * One recall question. The answer stays hidden until asked for; the owner says how it went,
 * and how sure he felt. The next date follows a rule he can read, and the card says why the
 * question is due. He can pin it, see it less often, retire it, or practise it another way.
 */
export function RecallCard({ item: initial, onChange }: { item: RecallItem; onChange?: (item: RecallItem) => void }) {
  const unsureId = useId();
  const [item, setItem] = useState(initial);
  const [shown, setShown] = useState(false);
  const [unsure, setUnsure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [exercise, setExercise] = useState<Exercise | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (change: () => Promise<RecallItem>, message: (next: RecallItem) => string) => {
    setBusy(true); setError(null);
    try { const next = await change(); setItem(next); setResult(message(next)); onChange?.(next); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Try again."); }
    finally { setBusy(false); }
  };
  const answer = (outcome: RecallResult) => void run(
    () => recordRecall(item.id, outcome === "right", { result: outcome, confidence: unsure ? "low" : "ok" }),
    (next) => (outcome === "right" ? `Nice. ${comesBack(next.interval_days)}` : comesBack(next.interval_days)),
  );
  const practise = async () => {
    setBusy(true); setError(null);
    try { setExercise(await requestExercise("recall_item", item.id)); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't make an exercise."); }
    finally { setBusy(false); }
  };

  return <article className="card recall" aria-label={item.question}>
    <p className="eyebrow">{item.state === "proposed" ? "Proposed recall question" : "Recall"}{item.pinned ? " · pinned" : ""}</p>
    <h3>{item.question}</h3>
    {item.state === "active" && item.why && !result && <p className="muted recall-why">{item.why}</p>}
    {item.state === "proposed" && !result && <div className="card-actions">
      <Button type="button" variant="outline" disabled={busy} onClick={() => void run(() => decideRecall(item.id, "accept"), () => "Added to your recall questions.")}>Keep it</Button>
      <Button type="button" disabled={busy} onClick={() => void run(() => decideRecall(item.id, "dismiss"), () => "Left out.")}>Not for me</Button>
    </div>}
    {item.state === "active" && !result && <>
      {shown
        ? <p className="recall-answer">{item.answer_hint}</p>
        : <Button type="button" variant="outline" onClick={() => setShown(true)}>Show the answer</Button>}
      {shown && <>
        <div className="card-actions" role="group" aria-label="How did it go?">
          <Button type="button" variant="primary" disabled={busy} onClick={() => answer("right")}>I remembered</Button>
          <Button type="button" disabled={busy} onClick={() => answer("partly")}>Partly</Button>
          <Button type="button" disabled={busy} onClick={() => answer("wrong")}>Not yet</Button>
        </div>
        <label className="check" htmlFor={unsureId}>
          <input id={unsureId} type="checkbox" checked={unsure} onChange={(e) => setUnsure(e.target.checked)} /> I wasn't sure of it
        </label>
      </>}
      <details className="recall-controls">
        <summary>More</summary>
        <div className="card-actions">
          <Button type="button" disabled={busy} onClick={() => void run(() => recallControl(item.id, item.pinned ? "unpin" : "pin"),
            (next) => (next.pinned ? "Pinned: its gap stays the same." : "Unpinned."))}>{item.pinned ? "Unpin" : "Pin the gap"}</Button>
          <Button type="button" disabled={busy} onClick={() => void run(() => recallControl(item.id, "slow-down"), (next) => `Less often. ${comesBack(next.interval_days)}`)}>Less often</Button>
          <Button type="button" disabled={busy} onClick={() => void run(() => recallControl(item.id, "retire"), () => "Retired. It won't come back.")}>Retire it</Button>
          {!exercise && <Button type="button" disabled={busy} onClick={() => void practise()}>Practise it another way</Button>}
        </div>
      </details>
    </>}
    {exercise && <ExerciseCard exercise={exercise} onChange={setExercise} />}
    {result && <p className="muted" role="status">{result}</p>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}
