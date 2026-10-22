import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import {
  ApiError, askRewrite, decideRepair, disputeFeedback, getRewrite, listActions, listAttempts, listRecall, newRequestId, recordAttempt, reviseAttempt,
  sendUsefulness,
} from "../../api/client";
import type { Action, AnswerRewrite, Attempt, AttemptFeedback, EvidenceType, RecallItem, Repair } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { MaterialRefLink } from "../sources/MaterialRefLink";
import { CommissionCard } from "../today/CommissionCard";
import { RecallCard } from "../today/RecallCard";
import { localDate } from "../today/useLocalDate";
import { MisconceptionsPanel } from "./MisconceptionsPanel";

/** Evidence labels say what was observed, never more. Nothing in V1 runs code. */
export const EVIDENCE_LABEL: Record<EvidenceType, string> = {
  self_report: "Self-reported",
  artifact_submitted: "Work submitted · not run",
  rubric_reviewed: "Reviewed against a rubric",
  execution_checked: "Checked by running it",
};

/**
 * A workspace's practice: its accepted work, recall questions, and attempts with feedback.
 * Personal items never appear here; they belong to Today and Me.
 */
export function PracticeView({ workspaceId }: { workspaceId: string }) {
  const headingId = useId();
  const [actions, setActions] = useState<Action[] | null>(null);
  const [recall, setRecall] = useState<RecallItem[]>([]);
  const [attempts, setAttempts] = useState<Attempt[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [all, items, made] = await Promise.all([listActions(workspaceId), listRecall(workspaceId), listAttempts(workspaceId)]);
      setActions(all.filter((a) => !a.personal && ["accepted", "in_progress", "deferred"].includes(a.state)));
      setRecall(items.filter((r) => r.state === "proposed" || (r.state === "active" && r.due_on !== null && r.due_on <= localDate())));
      setAttempts(made);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't load practice.");
    }
  }, [workspaceId]);
  useEffect(() => { void load(); }, [load]);

  const reloadAttempts = async () => setAttempts(await listAttempts(workspaceId));
  const repairs = (attempts ?? []).map((a) => a.repair).filter((r): r is Repair => r?.state === "suggested");

  return <section className="page practice" aria-labelledby={headingId}>
    <header className="page-header"><h2 id={headingId} className="sr-only">Practice</h2></header>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {!actions && !error && <Loading />}
    {actions && <>
      {recall.length > 0 && <section className="today-section" aria-label="Recall questions">
        <h3>Recall</h3>
        <div className="recall-stack">{recall.map((item) => <RecallCard key={item.id} item={item} />)}</div>
      </section>}
      <MisconceptionsPanel workspaceId={workspaceId} />
      <section className="today-section" aria-label="Your work here">
        <h3>Your work here</h3>
        {actions.length === 0
          ? <p className="muted">Nothing accepted in this workspace yet. Suggestions from your conversations wait in the Inbox.</p>
          : <ul className="card-list single">{actions.map((action) => <li key={action.id}>
            <CommissionCard action={action} onChange={(next) => setActions((previous) => previous?.map((a) => (a.id === next.id ? next : a)) ?? null)} />
          </li>)}</ul>}
      </section>
      {repairs.length > 0 && <section className="today-section" aria-label="Repair exercises">
        <h3>Suggested repair exercises</h3>
        <ul className="card-list single">{repairs.map((repair) => <li key={repair.id}><RepairCard repair={repair} onDecided={() => void reloadAttempts()} /></li>)}</ul>
      </section>}
      <AttemptForm workspaceId={workspaceId} actions={actions} onSaved={reloadAttempts} />
      <section className="today-section" aria-label="Attempts">
        <h3>Attempts</h3>
        {attempts?.length === 0 && <EmptyState title="No attempts yet">Answer a question in your own words above. You'll see feedback and its rubric here.</EmptyState>}
        <ul className="card-list single">{attempts?.map((attempt) => <li key={attempt.id}>
          <AttemptCard attempt={attempt} actions={actions} onRevised={() => void reloadAttempts()}
            onChange={(next) => setAttempts((previous) => previous?.map((a) => (a.id === next.id ? next : a)) ?? null)} />
        </li>)}</ul>
      </section>
    </>}
  </section>;
}

/** Saving keeps the text until the server has it; a retry reuses the same request, so it saves once. */
function AttemptForm({ workspaceId, actions, onSaved }: { workspaceId: string; actions: Action[]; onSaved: () => Promise<void> }) {
  const [prompt, setPrompt] = useState("");
  const [answer, setAnswer] = useState("");
  const [hints, setHints] = useState("0");
  const [actionId, setActionId] = useState("");
  const [requestId, setRequestId] = useState(newRequestId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const edit = (set: (value: string) => void) => (value: string) => { set(value); setRequestId(newRequestId()); };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!prompt.trim() || !answer.trim() || busy) return;
    setBusy(true); setError(null); setStatus("");
    try {
      const result = await recordAttempt(workspaceId, { prompt: prompt.trim(), answer, hints_used: Number(hints) || 0, action_id: actionId || null }, requestId);
      setPrompt(""); setAnswer(""); setHints("0"); setActionId(""); setRequestId(newRequestId());
      setStatus(`Saved. ${EVIDENCE_LABEL[result.evidence_type]}.`);
      void onSaved().catch(() => undefined);
    } catch (failure) {
      setError(failure instanceof ApiError ? `${failure.message} Your answer is still here.` : "Couldn't save the attempt. Your answer is still here.");
    } finally { setBusy(false); }
  };

  return <section className="today-section" aria-label="New attempt">
    <h3>Try it yourself</h3>
    <form className="card correct-form attempt-form" onSubmit={submit}>
      <Field label="Question or task"><input value={prompt} maxLength={4000} onChange={(e) => edit(setPrompt)(e.target.value)} placeholder="What are you answering?" /></Field>
      <Field label="Your answer" hint="Code goes in ``` fences. It's kept as submitted work; nothing runs it.">
        <textarea rows={6} value={answer} onChange={(e) => edit(setAnswer)(e.target.value)} />
      </Field>
      <div className="field-row">
        <Field label="Hints used"><input type="number" min={0} max={50} value={hints} onChange={(e) => edit(setHints)(e.target.value)} /></Field>
        {actions.length > 0 && <Field label="For"><select value={actionId} onChange={(e) => edit(setActionId)(e.target.value)}>
          <option value="">Nothing in particular</option>
          {actions.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}
        </select></Field>}
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!prompt.trim() || !answer.trim()}>Save attempt</Button>
        <p className="save-status" role="status">{status}</p>
      </div>
    </form>
  </section>;
}

function AttemptCard({ attempt, actions, onChange, onRevised }: { attempt: Attempt; actions: Action[]; onChange: (attempt: Attempt) => void; onRevised: () => void }) {
  const forAction = attempt.action_id ? actions.find((a) => a.id === attempt.action_id) : null;
  const when = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(attempt.created_at));
  return <article className="card attempt" aria-label={attempt.prompt}>
    <p className="eyebrow"><span className={`evidence evidence-${attempt.evidence_type}`}>{EVIDENCE_LABEL[attempt.evidence_type]}</span> · {when}{attempt.hints_used ? ` · ${attempt.hints_used} hint${attempt.hints_used === 1 ? "" : "s"}` : ""}</p>
    <h4>{attempt.prompt}</h4>
    {attempt.revises_id && <p className="muted">Your improved answer. The earlier one is kept as it was.</p>}
    {forAction && <p className="muted">For: {forAction.title}</p>}
    <pre className="attempt-answer" tabIndex={0} aria-label="Answer as submitted">{attempt.answer}</pre>
    {attempt.source_refs.length > 0 && <p className="ref-row">{attempt.source_refs.map((ref) => <MaterialRefLink key={`${ref.kind}:${ref.id}`} value={ref} />)}</p>}
    {attempt.feedback.length === 0
      ? <p className="muted">No feedback yet. Ask about this attempt in a conversation to get some.</p>
      : attempt.feedback.map((feedback) => <FeedbackItem key={feedback.id} feedback={feedback}
        onChange={(next) => onChange({ ...attempt, feedback: attempt.feedback.map((f) => (f.id === next.id ? next : f)) })} />)}
    {!attempt.revises_id && <RepairAnswer attempt={attempt} onRevised={onRevised} />}
  </article>;
}

const REWRITE_POLLS = 20;

/**
 * Repairing an answer: his own improved version first, saved as a new attempt; the
 * assistant's better version only after he has tried, or when he says he'd rather see it.
 */
function RepairAnswer({ attempt, onRevised }: { attempt: Attempt; onRevised: () => void }) {
  const [mode, setMode] = useState<"idle" | "improve" | "confirm">("idle");
  const [answer, setAnswer] = useState(attempt.answer);
  const [requestId, setRequestId] = useState(newRequestId);
  const [rewrite, setRewrite] = useState<AnswerRewrite | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tried = Boolean(attempt.revised_by?.length);

  const improve = async (event: FormEvent) => {
    event.preventDefault();
    if (!answer.trim() || answer === attempt.answer) return;
    setBusy(true); setError(null);
    try { await reviseAttempt(attempt.id, answer, 0, requestId); setMode("idle"); setRequestId(newRequestId()); onRevised(); }
    catch (failure) { setError(failure instanceof ApiError ? `${failure.message} Your answer is still here.` : "Couldn't save it. Your answer is still here."); }
    finally { setBusy(false); }
  };

  const show = async (asked: boolean) => {
    setBusy(true); setError(null); setMode("idle");
    try {
      let current = await askRewrite(attempt.id, asked, newRequestId());
      for (let i = 0; current.state === "queued" && i < REWRITE_POLLS; i++) {
        setRewrite(current);
        await new Promise((resolve) => setTimeout(resolve, 1500));
        current = (await getRewrite(attempt.id)) ?? current;
      }
      setRewrite(current);
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't get a better version."); }
    finally { setBusy(false); }
  };

  return <div className="repair-answer">
    {tried && <p className="muted">You've improved this answer; your new version is in the list.</p>}
    {mode === "idle" && <div className="card-actions">
      <Button type="button" variant="outline" onClick={() => setMode("improve")}>Improve this answer</Button>
      <Button type="button" busy={busy} onClick={() => (tried ? void show(false) : setMode("confirm"))}>Show me a better version</Button>
    </div>}
    {mode === "confirm" && <div className="confirm-row" role="group" aria-label="Before you see it">
      <p>You'll remember more if you try improving it yourself first.</p>
      <div className="card-actions">
        <Button type="button" variant="outline" onClick={() => setMode("improve")}>I'll try first</Button>
        <Button type="button" onClick={() => void show(true)}>Show it anyway</Button>
      </div>
    </div>}
    {mode === "improve" && <form className="correct-form" onSubmit={improve}>
      <Field label="Your improved answer" hint="Saved as a new attempt and gets its own feedback. The original stays as it was.">
        <textarea rows={6} value={answer} onChange={(e) => { setAnswer(e.target.value); setRequestId(newRequestId()); }} />
      </Field>
      <div className="card-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!answer.trim() || answer === attempt.answer}>Save improved answer</Button>
        <Button type="button" onClick={() => setMode("idle")}>Cancel</Button>
      </div>
    </form>}
    {rewrite && <RewriteView rewrite={rewrite} />}
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>;
}

function RewriteView({ rewrite }: { rewrite: AnswerRewrite }) {
  if (rewrite.state === "queued") return <p className="muted" role="status">Writing a better version…</p>;
  if (rewrite.state === "no_model") return <p className="muted" role="status">No model is connected, so there's no better version to show. Your own revision still counts.</p>;
  if (rewrite.state === "rejected") return <p className="muted" role="status">The version written didn't pass its checks, so it isn't shown.</p>;
  return <div className="feedback rewrite" aria-label="A better version">
    <p className="mark-head"><strong>A better version</strong></p>
    <pre className="attempt-answer" tabIndex={0}>{rewrite.text}</pre>
    <ul className="plain-list" aria-label="What changed">{rewrite.notes.map((note) => <li key={note.quote}>
      <q>{note.quote}</q> → {note.change}
    </li>)}</ul>
  </div>;
}

function FeedbackItem({ feedback, onChange }: { feedback: AttemptFeedback; onChange: (feedback: AttemptFeedback) => void }) {
  const reasonId = useId();
  const [useful, setUseful] = useState<boolean | null>(null);
  const [disputing, setDisputing] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const signal = async (value: boolean) => {
    const previous = useful;
    setUseful(value);
    try { await sendUsefulness("attempt_feedback", feedback.id, value); }
    catch { setUseful(previous); setError("Couldn't save that. Try again."); }
  };
  const dispute = async (event: FormEvent) => {
    event.preventDefault();
    if (!reason.trim()) return;
    setBusy(true); setError(null);
    try {
      await disputeFeedback(feedback.id, reason.trim());
      onChange({ ...feedback, disputed: true, disputes: [...feedback.disputes, { id: "local", reason: reason.trim(), created_at: new Date().toISOString() }] });
      setDisputing(false);
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't send the dispute."); }
    finally { setBusy(false); }
  };

  return <div className="feedback">
    <p className="mark-head"><strong>Feedback</strong>{feedback.disputed && <span className="badge">Disputed</span>}</p>
    <p>{feedback.text}</p>
    {feedback.rubric && <p className="rubric"><strong>Rubric:</strong> {feedback.rubric}</p>}
    <div className="card-actions">
      <Button type="button" aria-pressed={useful === true} onClick={() => void signal(true)}>Useful</Button>
      <Button type="button" aria-pressed={useful === false} onClick={() => void signal(false)}>Not useful</Button>
      {!feedback.disputed && !disputing && <Button type="button" onClick={() => setDisputing(true)}>Dispute</Button>}
    </div>
    {disputing && <form className="correct-form" onSubmit={dispute}>
      <div className="field">
        <label htmlFor={reasonId}>Why do you disagree?</label>
        <textarea id={reasonId} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      <div className="card-actions">
        <Button type="submit" variant="outline" busy={busy} disabled={!reason.trim()}>Send dispute</Button>
        <Button type="button" onClick={() => setDisputing(false)}>Cancel</Button>
      </div>
    </form>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>;
}

function RepairCard({ repair, onDecided }: { repair: Repair; onDecided: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const decide = async (decision: "accept" | "dismiss") => {
    setBusy(true); setError(null);
    try { await decideRepair(repair.id, decision); onDecided(); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(false); }
  };
  return <article className="card" aria-label={repair.title}>
    <h4>{repair.title}</h4>
    <p className="card-reason">{repair.prompt}</p>
    <div className="card-actions">
      <Button type="button" variant="outline" disabled={busy} onClick={() => void decide("accept")}>Try it</Button>
      <Button type="button" disabled={busy} onClick={() => void decide("dismiss")}>Not now</Button>
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}
