import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, acceptReview, cancelJob, disputeMark, getJob, getReview } from "../../api/client";
import { listReviews, requestStoredReview, type StoredReview } from "../../api/reviews";
import type { Note, NoteReview, ReviewMark } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { Notice, type NoticeState } from "../../ui/Notice";
import { textOf } from "../library/NoteEditor";
import { MaterialRefLink } from "../sources/MaterialRefLink";
import { MARK_KINDS, MarkLegend, ReviewMarks } from "./ReviewMarks";
import { navigate, paths, useSearch } from "../../router";

const POLL_MS = 1500;

type Status =
  | { phase: "pending"; jobId: string; reviewId: string }
  | { phase: "failed"; message: string; jobId?: string; reviewId?: string; paused?: boolean }
  | { phase: "done"; review: NoteReview };

/**
 * Reviews of a my note. The assistant marks the owner's text and may offer a polished version;
 * only the owner's explicit acceptance turns that into a new revision, and the original stays.
 */
export function ReviewPanel({ note, onAccepted }: { note: Note; onAccepted: () => void }) {
  const search = useSearch(); const query = new URLSearchParams(search);
  const hasCitation = query.has("review") || query.has("mark"); const reviewId = query.get("review");
  const hasMark = query.has("mark"); const markId = query.get("mark");
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState<"request" | "accept" | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [accepted, setAccepted] = useState<string | null>(null);
  const titleId = useId();
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const live = useRef(true);
  const generation = useRef(0);
  const [history, setHistory] = useState<StoredReview[]>([]);
  const [loading, setLoading] = useState(true);
  const [retryLoad, setRetryLoad] = useState(0);

  useEffect(() => { live.current = true; return () => { live.current = false; clearTimeout(timer.current); }; }, []);

  const follow = (jobId: string, reviewId: string) => {
    clearTimeout(timer.current);
    const token = ++generation.current;
    let failures = 0;
    const current = () => live.current && generation.current === token;
    const check = async () => {
      try {
        const job = await getJob(jobId);
        if (!current()) return;
        if (job.state === "succeeded") {
          const review = await getReview(note.id, reviewId);
          if (current()) setStatus({ phase: "done", review });
        } else if (["failed", "cancelled", "needs_reconciliation"].includes(job.state)) {
          setStatus({ phase: "failed", jobId, reviewId, message: job.error?.message ?? (job.state === "cancelled" ? "Review cancelled." : "The review couldn't be finished.") });
        } else {
          failures = 0;
          timer.current = setTimeout(() => void check(), POLL_MS);
        }
      } catch {
        if (!current()) return;
        if (++failures >= 3) setStatus({ phase: "failed", jobId, reviewId, paused: true, message: "Couldn't reconnect to the review. Retry checks the existing job." });
        else timer.current = setTimeout(() => void check(), POLL_MS);
      }
    };
    setStatus({ phase: "pending", jobId, reviewId });
    void check();
  };

  useEffect(() => {
    let active = true; const controller = new AbortController();
    clearTimeout(timer.current); ++generation.current;
    setStatus(null); setHistory([]); setLoading(true); setNotice(null); setAccepted(null);
    void listReviews(note.id, controller.signal).then(async (items) => {
      if (!active) return;
      setHistory(items);
      if (hasCitation) {
        if (!reviewId?.trim()) { setNotice({ message: "This link doesn't identify a saved review. Choose a saved review explicitly." }); return; }
        const selected = items.find((item) => item.review_id === reviewId);
        if (selected?.job && !selected.review) { follow(selected.job.id, reviewId); return; }
        const saved = await getReview(note.id, reviewId, controller.signal);
        if (!active) return;
        if (saved.id !== reviewId || saved.note_id !== note.id) throw new ApiError({ code: "not_found", message: "That saved review doesn't belong to this note." }, 404);
        if (!selected) setHistory((current) => [...current, { review_id: saved.id, note_revision: saved.note_revision, review: saved, job: null }]);
        setStatus({ phase: "done", review: saved }); return;
      }
      const latest = items[0];
      if (latest?.review) setStatus({ phase: "done", review: latest.review });
      else if (latest?.job) follow(latest.job.id, latest.review_id);
    }).catch((error) => {
      if (active) setNotice({ message: hasCitation && error instanceof ApiError && ["not_found", "route_missing"].includes(error.code) ? "The cited review isn't available for this note. It may have been removed or the link may be incorrect." : error instanceof ApiError ? error.message : "Couldn't load saved reviews.", action: { label: "Retry", run: () => setRetryLoad((n) => n + 1) } });
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; controller.abort(); ++generation.current; clearTimeout(timer.current); };
    // Each change restores persisted state for this exact note. Polling owns its own token.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [note.id, reviewId, hasCitation, retryLoad]);

  const cancel = async (id: string) => {
    const token = generation.current;
    try {
      await cancelJob(id);
      if (!live.current || token !== generation.current) return;
      ++generation.current; clearTimeout(timer.current);
      setStatus({ phase: "failed", message: "Review cancelled. Your note is unchanged." });
    } catch (error) { if (live.current && token === generation.current) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't cancel. Retry checking the existing review." }); }
  };

  const request = async () => {
    if (busy !== null || loading) return;
    const token = generation.current;
    setBusy("request"); setNotice(null); setAccepted(null);
    try {
      const job = await requestStoredReview(note.id, note.against);
      if (!live.current || token !== generation.current) return;
      navigate(paths.noteReview(note.id, job.review_id));
    } catch (error) {
      if (live.current && token === generation.current) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't ask for a review. Try again." });
    } finally { if (live.current) setBusy(null); }
  };

  const review = status?.phase === "done" && (!hasCitation || status.review.id === reviewId) ? status.review : null;

  const accept = async () => {
    if (!review) return;
    const token = generation.current;
    setBusy("accept"); setNotice(null);
    try {
      const result = await acceptReview(review.id, note.revision);
      if (!live.current || token !== generation.current) return;
      onAccepted();
      setStatus({ phase: "done", review: { ...review, state: "accepted", accepted_revision: result.note_revision } });
      setAccepted(`Accepted. Your original is kept as version ${note.revision_number}.`);
    } catch (error) {
      if (!live.current || token !== generation.current) return;
      setNotice({ message: error instanceof ApiError && error.code === "stale_revision"
        ? "The note changed after this review, so the polished version would undo your edits. Ask for a new review."
        : error instanceof ApiError ? error.message : "Couldn't accept the polished version." });
    } finally { if (live.current) setBusy(null); }
  };

  const displayedGeneration = generation.current;
  const setMark = (mark: ReviewMark) => {
    if (!live.current || displayedGeneration !== generation.current || !review) return;
    setStatus((current) => current?.phase === "done" && current.review.id === review.id ? { phase: "done", review: { ...current.review, marks: current.review.marks.map((m) => m.id === mark.id ? mark : m) } } : current);
  };

  const forThisVersion = review?.note_revision === note.revision || review?.accepted_revision === note.revision;
  // Marks anchor to the stored text of the reviewed revision, shown as text and never as markup.
  const reviewedText = review && review.note_revision === note.revision ? note.content : null;

  return <>
    <div className="card-actions">
      <Button type="button" variant="outline" busy={busy === "request"} disabled={loading || busy !== null || status?.phase === "pending" || (status?.phase === "failed" && status.paused === true)} onClick={() => void request()}>
        {review && !forThisVersion ? "Request a new review" : "Request review"}
      </Button>
    </div>
    {loading && <p role="status" className="muted">Loading saved reviews…</p>}
    {(history.length > 1 || hasCitation && history.length > 0) && <div className="field"><label htmlFor={`${titleId}-history`}>Saved reviews</label><select id={`${titleId}-history`} value={review?.id ?? (status?.phase === "pending" ? status.reviewId : "")} disabled={busy !== null} onChange={(e) => {
      const item = history.find((r) => r.review_id === e.target.value);
      if (!item) return;
      navigate(paths.noteReview(note.id, item.review_id));
    }}><option value="" disabled>Choose a saved review</option>{history.map((item, index) => <option key={item.review_id} value={item.review_id}>{index === 0 ? "Latest" : `Earlier ${index}`} · {item.review?.state ?? item.job?.state ?? "stored"}</option>)}</select></div>}
    <Notice notice={notice} />
    {accepted && <p className="notice notice-info" role="status">{accepted}</p>}
    {status && <section className="review" aria-labelledby={titleId}>
      <h3 id={titleId}>Review</h3>
      {status.phase === "pending" && <p className="muted" role="status"><span className="button-spinner" aria-hidden="true" /> Reviewing your note… <Button type="button" onClick={() => void cancel(status.jobId)}>Cancel review</Button></p>}
      {status.phase === "failed" && <div><p className="message-error">{status.message} Your note is unchanged.</p>{status.jobId && <div className="card-actions"><Button type="button" onClick={() => follow(status.jobId!, status.reviewId ?? status.jobId!)}>Retry</Button><Button type="button" onClick={() => void cancel(status.jobId!)}>Cancel review</Button></div>}</div>}
      {review && <>
        {review.accepted_revision && <p role="status">Polished version accepted. Your original is kept as an earlier version.</p>}
        {!!review.against.length && <p className="review-material">Material: {review.against.map((ref, index) => <MaterialRefLink key={index} value={ref} />)}</p>}
        {review.summary && <p>{review.summary}</p>}
        {hasMark && !review.marks.some((mark) => mark.id === markId) && <p role="status">The cited mark isn't available in this saved review. The review shown here is the one named by the link.</p>}
        <MarkLegend />
        {reviewedText !== null
          ? <ReviewMarks text={reviewedText} marks={review.marks} />
          : <p className="muted">{review.accepted_revision ? "These marks are for your original, kept as an earlier version." : "This review is for an earlier version of the note; its marks are listed below."}</p>}
        <MarkList review={review} showQuotes={reviewedText === null} onChange={setMark} citedMarkId={hasCitation ? markId : null} />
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

function MarkList({ review, showQuotes, onChange, citedMarkId }: { review: NoteReview; showQuotes: boolean; onChange: (mark: ReviewMark) => void; citedMarkId: string | null }) {
  if (!review.marks.length) return <p className="muted">No marks this time.</p>;
  return <ol className="mark-list" aria-label="Marks">
    {review.marks.map((mark) => <MarkItem key={mark.id} review={review} mark={mark} showQuote={showQuotes} onChange={onChange} cited={mark.id === citedMarkId} />)}
  </ol>;
}

function MarkItem({ review, mark, showQuote, onChange, cited }: { review: NoteReview; mark: ReviewMark; showQuote: boolean; onChange: (mark: ReviewMark) => void; cited: boolean }) {
  const item = useRef<HTMLLIElement | null>(null);
  useEffect(() => { if (cited) { item.current?.focus({ preventScroll: true }); item.current?.scrollIntoView({ block: "center" }); } }, [cited]);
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

  return <li ref={item} tabIndex={cited ? -1 : undefined} aria-label={cited ? "Cited review mark" : undefined} className={`mark-item mark-item-${mark.kind}`}>
    <p className="mark-head">
      <span className={`mark mark-${mark.kind}`}><Icon name={kind.icon} size={12} /></span>
      <span className="mark-label">{kind.label}</span>
      {cited && <span className="badge">Cited in debrief</span>}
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
