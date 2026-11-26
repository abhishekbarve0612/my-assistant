import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError, newRequestId } from "../../api/client";
import { getDsaCodeReview, guessDsaCodeReview, revealDsaCodeReview, startDsaCodeReview, type DsaCodeReport, type DsaCodeReview, type DsaSession } from "../../api/dsa";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { DsaCodeEditor } from "./DsaCodeEditor";
import { DsaStarterControl } from "./DsaStarterControl";
import { ProblemDetails } from "./ProblemDetails";

const pending = (review: DsaCodeReview | null) => review?.state === "queued" || review?.state === "running";
const guessPending = (review: DsaCodeReview | null) => review?.guided?.guesses.some((guess) => guess.state === "queued" || guess.state === "running") ?? false;
const VERDICTS = { looks_correct: "Looks correct on the cases considered", issues_found: "Potential issues found", uncertain: "Inconclusive" };
const CASES = { match: "Predicted match", mismatch: "Predicted mismatch", uncertain: "Uncertain" };

export function DsaCodeWorkbench({ session, code, onCodeChange, onClose, save, editable, writesLocked, editorPanel, chatPanel, onChatChanged }: {
  session: DsaSession; code: string; onCodeChange: (code: string) => void; onClose: () => void;
  save: () => Promise<boolean>; editable: boolean; writesLocked: boolean; editorPanel: HTMLElement | null;
  chatPanel: HTMLElement | null; onChatChanged: () => void;
}) {
  const [review, setReview] = useState<DsaCodeReview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const dispatch = useRef<{ key: string; id: string } | null>(null);
  const request = useRef<AbortController | null>(null);
  const isPending = pending(review);
  const checkingGuess = guessPending(review);
  const polling = isPending || checkingGuess;
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (busy) return;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const result = await getDsaCodeReview(session.id, abort.signal);
        if (abort.signal.aborted) return;
        setReview(result);
        setError(null);
        if (pending(result) || guessPending(result)) timer = setTimeout(() => void load(), 1500);
      } catch (err) {
        if (!abort.signal.aborted && !(err instanceof ApiError && err.code === "route_missing")) {
          setError(err instanceof Error ? err.message : "Couldn't load the AI review.");
        }
      } finally { if (!abort.signal.aborted) setLoading(false); }
    };
    if (polling) timer = setTimeout(() => void load(), 1500);
    else if (loading) void load();
    return () => { abort.abort(); clearTimeout(timer); };
  }, [session.id, polling, loading, refresh, busy]);

  const valid = !!code.trim() && Array.from(code).length <= 12000;
  const changed = !!review && review.code !== code;
  const act = async (key: string, run: (requestId: string, signal: AbortSignal) => Promise<DsaCodeReview>, postsToChat = false) => {
    if (request.current || loading) return false;
    const abort = new AbortController();
    request.current = abort;
    const attempt = dispatch.current?.key === key ? dispatch.current : { key, id: newRequestId() };
    dispatch.current = attempt;
    setBusy(true);
    setError(null);
    try {
      const result = await run(attempt.id, abort.signal);
      if (!abort.signal.aborted) {
        setReview(result);
        dispatch.current = null;
        if (postsToChat) onChatChanged();
        return true;
      }
    } catch (err) {
      if (!abort.signal.aborted) setError(err instanceof Error ? err.message : "Couldn't confirm the review action.");
    } finally {
      request.current = null;
      if (!abort.signal.aborted) setBusy(false);
    }
    return false;
  };
  const label = session.language === "java" ? "Java" : session.language === "typescript" ? "TypeScript" : "Solution";
  const starter = session.problem.starter[session.language];
  const feedback = <>
        {loading && editorPanel && <p role="status">Loading review…</p>}
        {error && <Notice notice={{ message: error, action: { label: "Refresh review", run: () => { setLoading(true); setRefresh((value) => value + 1); } } }} />}
        {isPending && <p role="status">{review?.state === "queued" ? "AI review queued…" : "AI is inspecting your code…"}</p>}
        {review?.message && <Notice notice={{ message: review.message }} />}
        {review && !review.message && !isPending && review.state !== "succeeded" && <Notice notice={{ message: "Review ended without a report. Your submitted code is saved." }} />}
        {review?.guided && <GuidedReview key={review.id} review={review} changed={changed} editable={editable && !writesLocked}
          busy={busy} checking={checkingGuess}
          reveal={(level) => act(`reveal:${review.id}:${level}`, (id, signal) => revealDsaCodeReview(session.id, review.id, level, id, signal))}
          guess={(answer) => act(`guess:${review.id}:${answer}`, (id, signal) => guessDsaCodeReview(session.id, review.id, answer, id, signal), true)} />}
        {review?.report && <details className="dsa-full-review" open>
          <summary>Full AI review</summary>
          {changed && <p className="dsa-caution" role="status">This report is for an earlier version. Submit the current draft to check your changes.</p>}
          <ReviewReport report={review.report} />
          {changed && <details><summary>Code used for this review</summary><pre>{review.code}</pre></details>}
        </details>}
  </>;

  const editor = <section aria-label={`${label} code editor`} className="dsa-workbench">
    <div className="dsa-heading-row"><h3>{label} editor</h3><Button onClick={onClose}>Close editor</Button></div>
    <details className="dsa-disclosure"><summary>{session.problem.label}</summary><ProblemDetails problem={session.problem} /></details>
      <section aria-label="Solution">
        {editable && !code.trim() && starter && <Button variant="outline" onClick={() => onCodeChange(starter)}>Insert starter code</Button>}
        {editable && !starter && ["java", "typescript"].includes(session.language) && <DsaStarterControl sessionId={session.id} code={code} onInsert={onCodeChange} />}
        <DsaCodeEditor language={session.language} code={code} onChange={onCodeChange} readOnly={!editable} />
        {editable && <div className="form-actions">
          <Button disabled={!valid || writesLocked || busy} onClick={() => void save()}>Save code</Button>
          <Button variant="primary" busy={busy} disabled={!valid || writesLocked || loading || polling || !!(review?.report || review?.guided) && !changed}
            onClick={() => void act(`code:${code}`, (id, signal) => startDsaCodeReview(session.id, code, id, signal), true)}>Submit code</Button>
        </div>}
        <p className="muted">Submit posts your code to the tutor chat and asks the grading model to inspect it. Case results are predictions.</p>
      </section>
  </section>;
  return <>{editorPanel && createPortal(editor, editorPanel)}{chatPanel && createPortal(feedback, chatPanel)}</>;
}

const isText = (value: unknown): value is string => typeof value === "string";
function GuidedReview({ review, changed, editable, busy, checking, reveal, guess }: {
  review: DsaCodeReview; changed: boolean; editable: boolean; busy: boolean; checking: boolean;
  reveal: (level: number) => Promise<boolean>; guess: (answer: string) => Promise<boolean>;
}) {
  const current = review.guided!;
  const draft = useStoredDraft(`dsa:guess:${review.id}`, "", isText);
  const newest = current.guesses.at(-1);
  const initial = newest?.verdict === "counterexample" ? "That input exposes a likely failure. What change would address it?"
    : current.has_case ? "I found a likely edge-case failure. What input would you try, and what should it return?"
    : current.verdict === "looks_correct" ? "I didn’t find a mismatch in the cases I reviewed."
      : current.verdict === "issues_found" ? "I found a potential issue in the submitted code." : "I couldn’t make a confident prediction for this submission.";
  const steps = ["Reveal a clue", "Reveal failing input", "Reveal the trace"];
  return <details className="dsa-guided" open>
    <summary>Guided review</summary>
    <p>{initial}</p>
    {changed && <p className="muted">This review is tied to the last submission. Your editor has newer changes.</p>}
    {newest && <div className="dsa-guess-result" role="status">
      {checking ? "Checking your case…" : newest.feedback ?? "I couldn’t assess this guess."}
      {newest.verdict === "counterexample" && <p className="muted">{newest.level === 0 && !newest.earlier_help ? "Counterexample found before any reveal." : "Counterexample found with recorded assistance."}</p>}
    </div>}
    {current.clue && <p><strong>Clue</strong> · {current.clue}</p>}
    {current.input && <><strong>Predicted failing input</strong><pre>{current.input}</pre></>}
    {current.trace && <div><p>Expected <code>{current.trace.expected}</code></p><p>Predicted <code>{current.trace.predicted}</code></p><p>{current.trace.why}</p></div>}
    {editable && current.has_case && <form onSubmit={event => {
      event.preventDefault();
      if (busy || checking || !draft.value.trim() || draft.value.length > 1600) return;
      const answer = draft.value;
      void guess(answer).then((saved) => { if (saved) draft.clear(); });
    }}>
      <Field label="Try a case"><textarea rows={2} placeholder="Input and what you expect it to return" value={draft.value} onChange={event => draft.setValue(event.target.value)} disabled={busy} maxLength={1600} /></Field>
      <Button type="submit" variant="primary" disabled={busy || checking || !draft.value.trim()}>Send guess</Button>
    </form>}
    <div className="form-actions">
      {current.has_case && current.level < 3 && <Button disabled={busy} onClick={() => void reveal(current.level + 1)}>{steps[current.level]}</Button>}
      {current.level < 4 && <Button disabled={busy} onClick={() => void reveal(4)}>Show full review</Button>}
    </div>
  </details>;
}

function ReviewReport({ report }: { report: DsaCodeReport }) {
  return <div className="dsa-review" aria-label="AI review results">
    <h3>{VERDICTS[report.verdict]}</h3>
    <p>{report.summary}</p>
    <p className="muted">Estimated time {report.time} · Extra space {report.space}</p>
    {!!report.issues.length && <ul>{report.issues.map((issue, index) => <li key={index}>
      <strong>{issue.line ? `Line ${issue.line} · ${issue.kind}` : issue.kind}</strong> — {issue.detail}
    </li>)}</ul>}
    {!!report.cases.length && <section><h4>Examples and edge cases reviewed</h4>{report.cases.map((item, index) => <article key={index} className="dsa-case">
      <strong>{item.example ? `Example ${item.example}` : "Edge case"} · {CASES[item.outcome]}</strong><pre>{item.input}</pre>
      <dl><dt>Expected</dt><dd><code>{item.expected}</code></dd><dt>Predicted from code</dt><dd><code>{item.predicted}</code></dd></dl><p>{item.why}</p>
    </article>)}</section>}
  </div>;
}
