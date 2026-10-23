import { useEffect, useRef, useState } from "react";
import { requestAttemptFeedback } from "../../api/activity";
import { cancelJob, getJob } from "../../api/client";
import type { Job } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { useOperation } from "../activity/useOperation";
interface Stored { job: Job | null; message: string }
const valid = (v: unknown): v is Stored => !!v && typeof v === "object" && "message" in v && typeof v.message === "string" && "job" in v && (v.job === null || (typeof v.job === "object" && "id" in v.job && typeof v.job.id === "string" && "state" in v.job));
/** Reloads only a known job; reconnecting never dispatches another feedback request. */
export function AttemptFeedbackRequest({ attemptId, onReady }: { attemptId: string; onReady: () => void }) {
  const saved = useStoredDraft<Stored>(`attempt-feedback-job:${attemptId}`, { job: null, message: "" }, valid);
  const op = useOperation(); const [pollError, setPollError] = useState<string | null>(null); const [manual, setManual] = useState(false); const [retry, setRetry] = useState(0); const count = useRef(0);
  const ready = useRef(onReady); ready.current = onReady;
  const job = saved.value.job; const pending = job?.state === "queued" || job?.state === "running";
  useEffect(() => {
    if (!job || !pending || manual) return;
    let active = true;
    const timeout = window.setTimeout(() => {
      getJob(job.id).then(latest => { if (!active) return; count.current++; saved.setValue({ ...saved.value, job: latest }); setPollError(null); if (latest.state === "succeeded") ready.current(); else if (count.current >= 60) setManual(true); }, error => { if (active) { setPollError(error instanceof Error ? error.message : "Couldn't check feedback."); setManual(true); } });
    }, 1000);
    return () => { active = false; clearTimeout(timeout); };
  }, [job, pending, manual, retry, saved.setValue]);
  return <section className="activity-section">
    {!job && <Button variant="outline" disabled={op.busy} onClick={() => void op.run("request-feedback", async id => { const result = await requestAttemptFeedback(attemptId, id); saved.setValue({ job: result.job, message: result.message }); count.current = 0; setManual(false); if (result.job?.state === "succeeded") ready.current(); })}>Request feedback</Button>}
    {saved.value.message && <p role="status">{saved.value.message}</p>}
    {pending && <><p role="status">{job.state === "queued" ? "Feedback queued." : "Reviewing your attempt…"} Your answer is already saved.</p><div className="card-actions"><Button disabled={op.busy} onClick={() => void op.run("cancel-feedback", async () => { saved.setValue({ ...saved.value, job: await cancelJob(job.id) }); })}>Cancel feedback</Button>{manual && <Button disabled={op.busy} onClick={() => { count.current = 0; setManual(false); setRetry(n => n + 1); }}>Check feedback status</Button>}</div></>}
    {job?.state === "succeeded" && <p role="status">Feedback saved with this attempt.</p>}
    {(job?.state === "failed" || job?.state === "cancelled" || job?.state === "needs_reconciliation") && <p role="status">{job.state === "failed" ? `Feedback failed. ${job.error?.message ?? "Your attempt is still saved."}` : job.state === "cancelled" ? "Feedback cancelled. Your attempt is still saved." : "Feedback outcome is uncertain. Check usage in Settings before requesting more work."}</p>}
    <Notice notice={op.error || pollError ? { message: op.error ?? pollError! } : null} />
    {saved.status === "unavailable" && pending && <p role="status">Local recovery is unavailable. Keep this page open to follow the feedback job.</p>}
  </section>;
}
