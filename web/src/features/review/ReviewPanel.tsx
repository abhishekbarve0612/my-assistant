import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, acceptReview, disputeMark, getJob, getReview, requestReview } from "../../api/client";
import type { Note, NoteReview, ReviewMark } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { Notice, type NoticeState } from "../../ui/Notice";
import { textOf } from "../library/NoteEditor";
import { MaterialRefLink } from "../sources/MaterialRefLink";
import { MARK_KINDS, MarkLegend, ReviewMarks } from "./ReviewMarks";

const POLL_MS = 1500;

type Status =
  | { phase: "pending"; jobId: string }
  | { phase: "failed"; message: string }
  | { phase: "done"; review: NoteReview };

/**
 * Reviews of a my note. The assistant marks the owner's text and may offer a polished version;
 * only the owner's explicit acceptance turns that into a new revision, and the original stays.
 */
export function ReviewPanel({ note, onAccepted }: { note: Note; onAccepted: () => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState<"request" | "accept" | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [accepted, setAccepted] = useState<string | null>(null);
  const titleId = useId();
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const live = useRef(true);

  useEffect(() => { live.current = true; return () => { live.current = false; clearTimeout(timer.current); }; }, []);

  // The review runs as a job; once it succeeds the review has the job's ID.
  const follow = (jobId: string, reviewId: string) => {
    const check = async () => {
      try {
        const job = await getJob(jobId);
        if (!live.current) return;
        if (job.state === "succeeded") {
          const review = await getReview(note.id, reviewId);
          if (live.current) setStatus({ phase: "done", review });
        } else if (job.state === "failed" || job.state === "cancelled" || job.state === "needs_reconciliation") {
          setStatus({ phase: "failed", message: job.error?.message ?? "The review couldn't be finished." });
        } else {
          timer.current = setTimeout(() => void check(), POLL_MS);
        }
      } catch {
        if (live.current) timer.current = setTimeout(() => void check(), POLL_MS * 2);
      }
    };
    void check();
  };

  const request = async () => {
    setBusy("request"); setNotice(null); setAccepted(null);
    try {
      const job = await requestReview(note.id);
      setStatus({ phase: "pending", jobId: job.id });
      follow(job.id, job.review_id);
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't ask for a review. Try again." });
    } finally { setBusy(null); }
  };

  const review = status?.phase === "done" ? status.review : null;

  const accept = async () => {
    if (!review) return;
    setBusy("accept"); setNotice(null);
    try {
      const result = await acceptReview(review.id, note.revision);
      setStatus({ phase: "done", review: { ...review, state: "accepted", accepted_revision: result.note_revision } });
      setAccepted(`Accepted. Your original is kept as version ${note.revision_number}.`);
      onAccepted();
    } catch (error) {
      setNotice({ message: error instanceof ApiError && error.code === "stale_revision"
        ? "The note changed after this review, so the polished version would undo your edits. Ask for a new review."
        : error instanceof ApiError ? error.message : "Couldn't accept the polished version." });
    } finally { setBusy(null); }
  };

  const setMark = (mark: ReviewMark) => {
    if (review) setStatus({ phase: "done", review: { ...review, marks: review.marks.map((m) => m.id === mark.id ? mark : m) } });
  };

  const forThisVersion = review?.note_revision === note.revision || review?.accepted_revision === note.revision;
  // Marks anchor to the stored text of the reviewed revision, shown as text and never as markup.
  const reviewedText = review && review.note_revision === note.revision ? note.content : null;

  return <>
    <div className="card-actions">
      <Button type="button" variant="outline" busy={busy === "request"} disabled={busy !== null || status?.phase === "pending"} onClick={() => void request()}>
        {review && !forThisVersion ? "Request a new review" : "Request review"}
      </Button>
    </div>
    <Notice notice={notice} />
    {accepted && <p className="notice notice-info" role="status">{accepted}</p>}
    {status && <section className="review" aria-labelledby={titleId}>
      <h3 id={titleId}>Review</h3>
      {status.phase === "pending" && <p className="muted" role="status"><span className="button-spinner" aria-hidden="true" /> Reviewing your note…</p>}
      {status.phase === "failed" && <p className="message-error">{status.message} Your note is unchanged.</p>}
      {review && <>
        {review.summary && <p>{review.summary}</p>}
        <MarkLegend />
        {reviewedText !== null
          ? <ReviewMarks text={reviewedText} marks={review.marks} />
          : <p className="muted">{review.accepted_revision ? "These marks are for your original, kept as an earlier version." : "This review is for an earlier version of the note; its marks are listed below."}</p>}
        <MarkList review={review} showQuotes={reviewedText === null} onChange={setMark} />
        <p className="rubric"><strong>Reviewed against:</strong> {review.rubric}</p>
        {review.polished && !review.accepted_revision && <div className="polished">
          <h4>Polished version</h4>
          <p className="muted">Your points and structure, with the marked places fixed. Accepting it makes a new version; your original stays.</p>
          {review.format === "html"
            ? <iframe title="Polished version" sandbox="" srcDoc={review.polished} className="reader-frame small" />
            : <pre className="polished-text" tabIndex={0} aria-label="Polished version">{review.polished}</pre>}
          <Button type="button" variant="primary" busy={busy === "accept"} disabled={busy !== null || !forThisVersion} onClick={() => void accept()}>Accept polished version</Button>
        </div>}
      </>}
    </section>}
  </>;
}

function MarkList({ review, showQuotes, onChange }: { review: NoteReview; showQuotes: boolean; onChange: (mark: ReviewMark) => void }) {
  if (!review.marks.length) return <p className="muted">No marks this time.</p>;
  return <ol className="mark-list" aria-label="Marks">
    {review.marks.map((mark) => <MarkItem key={mark.id} review={review} mark={mark} showQuote={showQuotes} onChange={onChange} />)}
  </ol>;
}

function MarkItem({ review, mark, showQuote, onChange }: { review: NoteReview; mark: ReviewMark; showQuote: boolean; onChange: (mark: ReviewMark) => void }) {
  const kind = MARK_KINDS[mark.kind];
  const [disputing, setDisputing] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const reasonId = useId();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!reason.trim()) return;
    setBusy(true); setError(null);
    try { onChange(await disputeMark(review.id, mark.id, reason.trim())); setDisputing(false); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't send the dispute."); }
    finally { setBusy(false); }
  };

  return <li className={`mark-item mark-item-${mark.kind}`}>
    <p className="mark-head">
      <span className={`mark mark-${mark.kind}`}><Icon name={kind.icon} size={12} /></span>
      <span className="mark-label">{kind.label}</span>
      {mark.disputed && <span className="badge">Disputed</span>}
      {mark.stale && <span className="badge">Text has changed</span>}
    </p>
    {showQuote && mark.quote && <p className="mark-quote">“{textOf(mark.quote, review.format)}”</p>}
    <p>{mark.message}</p>
    {mark.suggestion && <p className="muted">Suggested: “{mark.suggestion}”</p>}
    {mark.source_ref && <p><MaterialRefLink value={mark.source_ref} /></p>}
    {!mark.disputed && !disputing && mark.kind !== "good" && <Button type="button" onClick={() => setDisputing(true)}>Dispute</Button>}
    {disputing && <form className="correct-form" onSubmit={submit}>
      <div className="field">
        <label htmlFor={reasonId}>Why do you disagree?</label>
        <textarea id={reasonId} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="card-actions">
        <Button type="submit" variant="outline" busy={busy} disabled={!reason.trim()}>Send dispute</Button>
        <Button type="button" onClick={() => setDisputing(false)}>Cancel</Button>
      </div>
    </form>}
  </li>;
}
