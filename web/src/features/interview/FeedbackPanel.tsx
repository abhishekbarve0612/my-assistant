import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, disputeScore, getInterviewFeedback, newRequestId, retryInterviewFeedback } from "../../api/client";
import type { InterviewDelivery, InterviewFeedback, InterviewReview, InterviewScore } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { dimensionLabel } from "./kinds";

const POLL_MS = 5_000;

/**
 * Feedback on each question: a score per rubric dimension, each quoting the answer, the help
 * used, and the one gap to work on. Any score can be disputed; the dispute is kept with it.
 */
export function FeedbackPanel({ sessionId, live = false }: { sessionId: string; live?: boolean }) {
  const [feedback, setFeedback] = useState<InterviewFeedback | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);

  const load = useCallback(async () => {
    try { setFeedback(await getInterviewFeedback(sessionId)); setError(null); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load the feedback."); }
  }, [sessionId]);
  useEffect(() => { void load(); }, [load, live]);

  // Reviews are written in the background; check again while any is still on its way.
  const waiting = live || !!feedback?.reviews.some((r) => r.state === "queued") || feedback?.reviews.length === 0;
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [waiting, load]);

  const retry = async () => {
    setRetrying(true);
    try { setFeedback(await retryInterviewFeedback(sessionId, newRequestId())); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't ask again."); }
    finally { setRetrying(false); }
  };

  const reviews = feedback?.reviews ?? [];
  const retryable = reviews.some((r) => r.state === "rejected" || r.state === "no_model");

  return <section className="today-section interview-feedback" aria-labelledby={`feedback-${sessionId}`}>
    <h2 id={`feedback-${sessionId}`}>Feedback</h2>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {feedback?.delivery && <DeliveryCard delivery={feedback.delivery} />}
    {feedback && !reviews.length && <p className="muted" role="status">{live ? "Feedback on each answer appears here when you move to the next question." : "Preparing feedback on your answers…"}</p>}
    {reviews.map((review) => <ReviewCard key={review.id} review={review} onChange={(score) => setFeedback((current) => current && {
      ...current, reviews: current.reviews.map((r) => r.id === review.id ? { ...r, scores: r.scores.map((s) => s.id === score.id ? score : s) } : r),
    })} />)}
    {retryable && <Button type="button" variant="outline" busy={retrying} onClick={() => void retry()}>Ask for feedback again</Button>}
  </section>;
}

const minutes = (seconds: number) => seconds >= 60 ? `${Math.floor(seconds / 60)} min ${String(Math.round(seconds % 60)).padStart(2, "0")} s` : `${Math.round(seconds)} s`;

/** How the spoken answers sounded: pace, filler words, length. Counted, so no model needed. */
function DeliveryCard({ delivery }: { delivery: InterviewDelivery }) {
  const fillers = Object.entries(delivery.fillers);
  return <article className="card interview-delivery" aria-label="How it sounded">
    <h3>How it sounded</h3>
    <p>{delivery.pace !== null ? `About ${delivery.pace} words a minute` : "Pace not timed"} over {minutes(delivery.seconds)} of speaking
      {fillers.length ? `; filler words: ${fillers.map(([word, n]) => `"${word}" ×${n}`).join(", ")}.` : "; no filler words heard."}</p>
    {delivery.focus.length > 0 && <p><strong>To work on:</strong> {delivery.focus.join(" and ")}.</p>}
    {delivery.questions.some((q) => q.notes.length) && <ul>
      {delivery.questions.filter((q) => q.notes.length).map((q) => <li key={q.question_id}>Question {q.number}: {q.notes.join(" ")}</li>)}
    </ul>}
    <p className="muted">{delivery.caveat} About 120-160 words a minute is easy to follow on a call.</p>
  </article>;
}

const STATE_TEXT: Record<Exclude<InterviewReview["state"], "ready">, string> = {
  queued: "Feedback is being prepared…",
  unanswered: "Not answered, so there is nothing to score.",
  no_model: "No live model is set up, so this answer wasn't scored. Nothing was made up in its place.",
  rejected: "The feedback didn't hold up to its checks (every score must quote your answer), so it wasn't kept.",
};

function ReviewCard({ review, onChange }: { review: InterviewReview; onChange: (score: InterviewScore) => void }) {
  const help = review.help;
  return <article className="card interview-review" aria-label={review.question_text}>
    <h3>{review.question_text}</h3>
    {review.state !== "ready"
      ? <p className="muted" role={review.state === "queued" ? "status" : undefined}>{STATE_TEXT[review.state]}</p>
      : <>
        {review.summary && <p>{review.summary}</p>}
        {review.gap && <p><strong>To work on:</strong> {review.gap}</p>}
        <p className="muted">Help used: {help.hints} {help.hints === 1 ? "hint" : "hints"}
          {help.clarifications ? `, ${help.clarifications} ${help.clarifications === 1 ? "clarification" : "clarifications"}` : ""}.
          {help.hints > 0 ? " Answers reached with hints count as weaker evidence." : ""}</p>
        <table className="score-table">
          <caption className="sr-only">Scores out of 4</caption>
          <thead><tr><th scope="col">Dimension</th><th scope="col">Score</th><th scope="col">Why</th><th scope="col"><span className="sr-only">Dispute</span></th></tr></thead>
          <tbody>{review.scores.map((score) => <ScoreRow key={score.id} score={score} onChange={onChange} />)}</tbody>
        </table>
      </>}
    {review.problem && review.state === "rejected" && <details><summary>What failed</summary><p className="muted">{review.problem}</p></details>}
  </article>;
}

function ScoreRow({ score, onChange }: { score: InterviewScore; onChange: (score: InterviewScore) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [requestId] = useState(newRequestId);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!reason.trim()) return;
    setBusy(true); setError(null);
    try { onChange(await disputeScore(score.id, reason.trim(), requestId)); setOpen(false); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save the dispute."); }
    finally { setBusy(false); }
  };

  const label = dimensionLabel(score.dimension);
  return <>
    <tr>
      <th scope="row">{label}</th>
      <td><span className={`score score-${score.score}`}>{score.score}/4</span></td>
      <td>
        <q className={score.quote_from === "question" ? "quote-question" : undefined}>{score.quote}</q>
        {score.quote_from === "question" && <small> (from the question: something left out)</small>}
        <br /><span className="muted">{score.note}</span>
      </td>
      <td>{score.disputed
        ? <span className="tag">Disputed</span>
        : <Button type="button" aria-expanded={open} aria-label={`Dispute the ${label.toLowerCase()} score`} onClick={() => setOpen(!open)}>Dispute</Button>}</td>
    </tr>
    {open && <tr><td colSpan={4}>
      <form className="inline-form" onSubmit={submit}>
        <label htmlFor={`dispute-${score.id}`} className="sr-only">Why is the {label.toLowerCase()} score wrong?</label>
        <input id={`dispute-${score.id}`} placeholder="What did the score miss?" maxLength={4000} value={reason} onChange={(e) => setReason(e.target.value)} />
        <Button type="submit" variant="outline" busy={busy} disabled={!reason.trim()}>Save dispute</Button>
      </form>
      {error && <p className="field-error" role="alert">{error}</p>}
    </td></tr>}
  </>;
}
