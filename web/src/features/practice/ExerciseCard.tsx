import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { answerExercise, ApiError, getExercise, markExercise, newRequestId, retryExercise } from "../../api/client";
import type { Exercise, ExerciseResult } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { MaterialRefLink } from "../sources/MaterialRefLink";

const POLL_MS = 4_000;
const RESULT_TEXT: Record<ExerciseResult, string> = { correct: "Correct", partly: "Partly right", wrong: "Not right yet" };
const MARK_TEXT = { mistake: "Mistake", missed: "Missed", clarity: "Unclear", good: "Good" } as const;

/**
 * One practice exercise: the prompt, one hint (counted), his answer, then the check. What a
 * correct answer says appears only after he answers. Without a model he marks it himself.
 */
export function ExerciseCard({ exercise: initial, onChange }: { exercise: Exercise; onChange?: (exercise: Exercise) => void }) {
  const answerId = useId();
  const [exercise, setExercise] = useState(initial);
  const [answer, setAnswer] = useState("");
  const [hintShown, setHintShown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [requestId, setRequestId] = useState(newRequestId);

  const changed = useRef(onChange);
  changed.current = onChange;
  useEffect(() => setExercise(initial), [initial]);
  const update = (next: Exercise) => { setExercise(next); changed.current?.(next); };

  // Preparing and checking happen in the background; look again until they finish.
  const waiting = exercise.state === "preparing" || exercise.grade_state === "queued";
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => {
      void getExercise(exercise.id).then((next) => { setExercise(next); changed.current?.(next); }).catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [waiting, exercise.id]);

  const run = async (change: () => Promise<Exercise>) => {
    setBusy(true); setError(null);
    try { update(await change()); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Try again."); }
    finally { setBusy(false); }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!answer.trim()) return;
    void run(() => answerExercise(exercise.id, answer, hintShown ? 1 : 0, requestId));
  };

  const answered = exercise.state === "answered" || exercise.state === "graded";
  return <article className="card exercise" aria-label={`${exercise.format_label}: ${exercise.target.label}`}>
    <p className="eyebrow">{exercise.format_label}</p>
    {exercise.state === "preparing" && <p className="muted" role="status">Preparing your exercise…</p>}
    {(exercise.state === "no_model" || exercise.state === "rejected") && <>
      <p className="muted">{exercise.state === "no_model"
        ? "No live model is set up, so no exercise was written. Nothing was made up in its place."
        : "The exercise didn't pass its checks (it must not give the answer away), so it wasn't shown."}</p>
      <Button type="button" variant="outline" busy={busy} onClick={() => void run(() => retryExercise(exercise.id))}>Try again</Button>
    </>}
    {exercise.prompt && <p className="exercise-prompt">{exercise.prompt}</p>}
    {exercise.source_ref && <p className="ref-row"><MaterialRefLink value={exercise.source_ref} /></p>}

    {exercise.state === "ready" && <form className="correct-form" onSubmit={submit}>
      {exercise.hint && (hintShown
        ? <p className="exercise-hint"><strong>Hint:</strong> {exercise.hint} <span className="muted">(an answer with a hint doesn't count toward a fix)</span></p>
        : <Button type="button" onClick={() => setHintShown(true)}>Show a hint</Button>)}
      <div className="field">
        <label htmlFor={answerId}>Your answer</label>
        <textarea id={answerId} rows={5} value={answer} onChange={(e) => { setAnswer(e.target.value); setRequestId(newRequestId()); }} />
      </div>
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!answer.trim()}>Check my answer</Button>
      </div>
    </form>}

    {answered && <>
      <details>
        <summary>Your answer{exercise.hints_used ? " (with a hint)" : ""}</summary>
        <pre className="attempt-answer">{exercise.answer}</pre>
      </details>
      {exercise.state === "graded" && exercise.result && <div className="exercise-result">
        <p><span className={`badge result-${exercise.result}`}>{RESULT_TEXT[exercise.result]}</span>
          {exercise.result_origin === "owner" && <span className="muted"> · marked by you</span>}</p>
        {exercise.summary && <p>{exercise.summary}</p>}
        {exercise.marks.length > 0 && <ul className="plain-list exercise-marks">{exercise.marks.map((mark, i) => <li key={i}>
          <span className={`mark-kind mark-${mark.kind}`}>{MARK_TEXT[mark.kind]}</span> <q>{mark.quote}</q> <span className="muted">{mark.message}</span>
        </li>)}</ul>}
      </div>}
      {exercise.state === "answered" && exercise.grade_state === "queued" && <p className="muted" role="status">Checking your answer…</p>}
      {exercise.state === "answered" && exercise.grade_state !== "queued" && <>
        <p className="muted">{exercise.grade_state === "rejected"
          ? "The check didn't hold up (every point must quote your answer), so it wasn't kept."
          : "No live model checked this. Compare with the answer below and mark it yourself."}</p>
        <div className="card-actions" role="group" aria-label="Mark it yourself">
          <Button type="button" disabled={busy} onClick={() => void run(() => markExercise(exercise.id, "correct"))}>I got it right</Button>
          <Button type="button" disabled={busy} onClick={() => void run(() => markExercise(exercise.id, "partly"))}>Partly</Button>
          <Button type="button" disabled={busy} onClick={() => void run(() => markExercise(exercise.id, "wrong"))}>I got it wrong</Button>
          {exercise.grade_state === "rejected" && <Button type="button" variant="outline" disabled={busy} onClick={() => void run(() => retryExercise(exercise.id))}>Check again</Button>}
        </div>
      </>}
      {(exercise.expected || exercise.rubric.length > 0) && <div className="exercise-expected">
        {exercise.expected && <p><strong>A correct answer:</strong> {exercise.expected}</p>}
        {exercise.rubric.length > 0 && <><p><strong>It covers:</strong></p><ul className="plain-list">{exercise.rubric.map((point) => <li key={point}>{point}</li>)}</ul></>}
      </div>}
    </>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}
