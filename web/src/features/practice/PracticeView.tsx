import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  ApiError, askRewrite, decideRepair, disputeFeedback, getRewrite, listActions, listAttempts, listRecall, newRequestId, recordAttempt, reviseAttempt,
  sendUsefulness,
} from "../../api/client";
import type { Action, AnswerRewrite, Attempt, AttemptFeedback, EvidenceType, RecallItem, Repair } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Link, paths, useSearch } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { useRevealedFormFocus } from "../../ui/useRevealedFormFocus";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { MaterialRefLink } from "../sources/MaterialRefLink";
import { CommissionCard } from "../today/CommissionCard";
import { RecallCard } from "../today/RecallCard";
import { useOwnerTime } from "../today/useLocalDate";
import { MisconceptionsPanel, PreparedExercise } from "./MisconceptionsPanel";
import { DeferredPanel } from "../../ui/DeferredPanel";
const loadLabs = () => import("../labs/LabsPanel");

interface AttemptDraft { prompt: string; answer: string; hints: string; actionId: string; requestId: string }
const validDraft = (value: unknown): value is AttemptDraft => !!value && typeof value === "object" && ["prompt", "answer", "hints", "actionId", "requestId"].every((key) => key in value && typeof (value as Record<string, unknown>)[key] === "string");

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
  const clock = useOwnerTime();
  const query = new URLSearchParams(useSearch()); const recallId = query.get("recall"); const misconceptionId = query.get("misconception");
  const exerciseId = query.get("exercise");
  const labRequested = query.has("lab"); const labId = query.get("lab"); const runId = query.get("run");
  const headingId = useId();
  const [actions, setActions] = useState<Action[] | null>(null);
  const [recall, setRecall] = useState<RecallItem[]>([]);
  const [attempts, setAttempts] = useState<Attempt[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const generation = useRef(0);
  const load = useCallback(async () => {
    const token = ++generation.current; setError(null);
    try {
      const [all, items, made] = await Promise.all([listActions(workspaceId), listRecall(workspaceId), listAttempts(workspaceId)]);
      if (token !== generation.current) return;
      setActions(all.filter((a) => !a.personal && ["accepted", "in_progress", "deferred"].includes(a.state)));
      setRecall(items);
      setAttempts(made);
    } catch (failure) {
      if (token === generation.current) setError(failure instanceof ApiError ? failure.message : "Couldn't load practice.");
    }
  }, [workspaceId, recallId]);
  useEffect(() => { void load(); return () => { ++generation.current; }; }, [load]);

  const reloadAttempts = async () => {
    const token = ++generation.current;
    try { const found = await listAttempts(workspaceId); if (token === generation.current) { setAttempts(found); setError(null); } }
    catch { if (token === generation.current) setError("Your work was saved, but the attempt list could not be refreshed. Retry to see the latest records."); }
  };
  const due = recall.filter((r) => recallId ? r.id === recallId : r.state === "proposed" || (clock.today !== null && r.state === "active" && r.due_on !== null && r.due_on <= clock.today));
  const repairs = (attempts ?? []).map((a) => a.repair).filter((r): r is Repair => r?.state === "suggested");

  return <section className="page practice" aria-labelledby={headingId}>
    <header className="page-header"><h2 id={headingId}>Practice</h2></header>
    <nav className="practice-activities" aria-label="Practice activities">
      <Link className="button button-outline" to={paths.dsaSetup(workspaceId)}>Practise a DSA problem</Link>
      <Link className="button button-outline" to={labRequested ? paths.view(workspaceId, "practice") : paths.lab(workspaceId, "")}>{labRequested ? "Close scenario labs" : "Open scenario labs"}</Link>
    </nav>
    {labRequested && <DeferredPanel name="scenario labs" load={loadLabs}>{({ LabsPanel }) => <LabsPanel key={workspaceId} workspaceId={workspaceId} labId={labId} runId={runId} />}</DeferredPanel>}
    {(recallId || misconceptionId || exerciseId) && <p>Opened from a specific practice reference. <Link to={paths.view(workspaceId, "practice")}>Show all practice</Link></p>}
    {exerciseId && <PreparedExercise key={`${workspaceId}:${exerciseId}`} workspaceId={workspaceId} exerciseId={exerciseId} />}
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    <Notice notice={clock.error ? { message: clock.error, action: { label: "Retry timezone", run: clock.reload } } : null} />
    {!clock.today && !clock.error && !recallId && <Loading label="Checking which recall questions are due…" />}
    {!actions && !error && <Loading />}
    {actions && <>
      {recallId && due.length === 0 && <p role="status">The cited recall question isn't available in this workspace.</p>}
      {due.length > 0 && <section className="today-section" aria-label="Recall questions">
        <h3>Recall</h3>
        <div className="recall-stack">{due.map((item) => <RecallCard key={item.id} item={item} />)}</div>
      </section>}
      <MisconceptionsPanel workspaceId={workspaceId} targetId={misconceptionId} selectedExerciseId={exerciseId} />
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
        {attempts && <AttemptHistory key={workspaceId} attempts={attempts} actions={actions} onRevised={() => void reloadAttempts()}
          onChange={(next) => setAttempts((previous) => previous?.map((a) => a.id === next.id ? next : a) ?? null)} />}
      </section>
    </>}
  </section>;
}

/** Saving keeps the text until the server has it; a retry reuses the same request, so it saves once. */
function AttemptForm({ workspaceId, actions, onSaved }: { workspaceId: string; actions: Action[]; onSaved: () => Promise<void> }) {
  const initial = useRef<AttemptDraft>({ prompt: "", answer: "", hints: "0", actionId: "", requestId: newRequestId() });
  const draft = useStoredDraft(`practice-attempt:${workspaceId}`, initial.current, validDraft);
  const { prompt, answer, hints, actionId, requestId } = draft.value;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hintsError, setHintsError] = useState<string>();
  const [actionError, setActionError] = useState<string>();
  const [status, setStatus] = useState("");
  const writer = useRef<AbortController | null>(null);
  const hintsInput = useRef<HTMLInputElement>(null);
  const actionInput = useRef<HTMLSelectElement>(null);
  useEffect(() => () => writer.current?.abort(), []);
  const edit = (key: "prompt" | "answer" | "hints" | "actionId") => (value: string) => {
    if (writer.current) return;
    draft.setValue((current) => ({ ...current, [key]: value, requestId: newRequestId() }));
    setStatus(""); setError(null); setHintsError(undefined); setActionError(undefined);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!prompt.trim() || !answer.trim() || writer.current) return;
    if (hints && (!/^\d{1,2}$/.test(hints) || Number(hints) > 50)) { setHintsError("Use a whole number from 0 to 50."); hintsInput.current?.focus(); return; }
    if (actionId && !actions.some((action) => action.id === actionId)) { setActionError("Choose an available task or Nothing in particular."); actionInput.current?.focus(); return; }
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null); setStatus("");
    try {
      const result = await recordAttempt(workspaceId, { prompt: prompt.trim(), answer, hints_used: Number(hints) || 0, action_id: actionId || null }, requestId, controller.signal);
      if (controller.signal.aborted) return;
      draft.clear();
      setStatus(`Saved. ${EVIDENCE_LABEL[result.evidence_type]}.`);
      void onSaved().catch(() => undefined);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof ApiError ? `${failure.message} Your answer is still here.` : "Couldn't confirm the attempt was saved. Your answer is still here.");
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <section className="today-section" aria-label="New attempt">
    <h3>Try it yourself</h3>
    <form className="card correct-form attempt-form" noValidate onSubmit={submit}>
      <Field label="Question or task"><input disabled={busy} value={prompt} maxLength={4000} onChange={(e) => edit("prompt")(e.target.value)} placeholder="What are you answering?" /></Field>
      <Field label="Your answer" hint="Code goes in ``` fences. It's kept as submitted work; nothing runs it.">
        <textarea rows={6} disabled={busy} value={answer} onChange={(e) => edit("answer")(e.target.value)} />
      </Field>
      <div className="field-row">
        <Field label="Hints used" error={hintsError}><input ref={hintsInput} disabled={busy} type="number" min={0} max={50} value={hints} onChange={(e) => edit("hints")(e.target.value)} /></Field>
        {(actions.length > 0 || actionId) && <Field label="For" error={actionError}><select ref={actionInput} disabled={busy} value={actionId} onChange={(e) => edit("actionId")(e.target.value)}>
          <option value="">Nothing in particular</option>
          {actionId && !actions.some((action) => action.id === actionId) && <option value={actionId} disabled>Task no longer available</option>}
          {actions.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}
        </select></Field>}
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!prompt.trim() || !answer.trim()}>Save attempt</Button>
        {(prompt || answer || actionId) && <Button disabled={busy} onClick={() => { draft.clear(); setError(null); setHintsError(undefined); setActionError(undefined); setStatus(""); }}>Discard attempt draft</Button>}
        <p className="save-status" role="status">{status}</p>
      </div>
      <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until saved." : draft.recovered && (prompt || answer) ? "Recovered your unfinished practice attempt." : draft.status === "saved" ? "Attempt draft saved on this device." : "Unfinished answers recover on this device until saved or discarded."}</p>
    </form>
  </section>;
}

/** Bound the visible loaded window without unmounting an editor the owner already opened. */
function AttemptHistory({ attempts, actions, onChange, onRevised }: { attempts: Attempt[]; actions: Action[]; onChange: (attempt: Attempt) => void; onRevised: () => void }) {
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(20);
  const [visited, setVisited] = useState<Set<string>>(() => new Set());
  const normalized = query.trim().toLocaleLowerCase();
  const matching = attempts.filter(a => !normalized || `${a.prompt} ${a.answer}`.toLocaleLowerCase().includes(normalized));
  const visible = matching.slice(0, limit);
  const visibleIds = new Set(visible.map(a => a.id));
  const signature = visible.map(a => a.id).join("\0");
  useEffect(() => {
    setVisited(previous => visible.some(a => !previous.has(a.id)) ? new Set([...previous, ...visible.map(a => a.id)]) : previous);
  }, [signature]);
  return <>
    {(attempts.length > 20 || query) && <><Field label="Find loaded attempts" hint="Searches the questions and answers already loaded in this workspace."><input type="search" value={query} onChange={e => { setQuery(e.target.value); setLimit(20); }} /></Field>
      <p className="muted" role="status">Showing {visible.length} of {matching.length} matching attempts · {attempts.length} loaded.</p></>}
    {normalized && matching.length === 0 && <p>No loaded attempts match this search.</p>}
    <ul className="card-list single">{attempts.filter(a => visibleIds.has(a.id) || visited.has(a.id)).map(attempt => <li key={attempt.id} hidden={!visibleIds.has(attempt.id)}>
      <AttemptCard attempt={attempt} actions={actions} onRevised={onRevised} onChange={onChange} />
    </li>)}</ul>
    {matching.length > limit && <Button onClick={() => setLimit(current => current + 20)}>Show more loaded attempts</Button>}
  </>;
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
interface ImprovedDraft { base: string; answer: string; requestId: string }
const validImproved = (value: unknown): value is ImprovedDraft => !!value && typeof value === "object" && "base" in value && typeof value.base === "string" && "answer" in value && typeof value.answer === "string" && "requestId" in value && typeof value.requestId === "string";
function waitForRewrite(signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const done = () => { clearTimeout(timer); signal.removeEventListener("abort", done); resolve(); };
    const timer = setTimeout(done, 1500);
    signal.addEventListener("abort", done, { once: true });
    if (signal.aborted) done();
  });
}

/**
 * Repairing an answer: his own improved version first, saved as a new attempt; the
 * assistant's better version only after he has tried, or when he says he'd rather see it.
 */
function RepairAnswer({ attempt, onRevised }: { attempt: Attempt; onRevised: () => void }) {
  const initial = useRef<ImprovedDraft>({ base: attempt.answer, answer: attempt.answer, requestId: newRequestId() });
  const draft = useStoredDraft(`practice-improved:${attempt.id}`, initial.current, validImproved);
  const matches = draft.value.base === attempt.answer;
  const { answer, requestId } = matches ? draft.value : initial.current;
  const [mode, setMode] = useState<"idle" | "improve" | "confirm">(draft.recovered && matches && answer !== attempt.answer ? "improve" : "idle");
  const { contentRef, triggerRef } = useRevealedFormFocus(mode === "improve");
  const [rewrite, setRewrite] = useState<AnswerRewrite | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const writer = useRef<AbortController | null>(null);
  useEffect(() => () => writer.current?.abort(), []);
  useEffect(() => { if (!matches) { draft.clear(); setError("The original answer changed. Your earlier revision draft was not applied."); } }, [attempt.answer]);
  const tried = Boolean(attempt.revised_by?.length);

  const improve = async (event: FormEvent) => {
    event.preventDefault();
    if (!answer.trim() || answer === attempt.answer || writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null);
    try { await reviseAttempt(attempt.id, answer, 0, requestId, controller.signal); if (!controller.signal.aborted) { draft.clear(); setMode("idle"); onRevised(); } }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? `${failure.message} Your answer is still here.` : "Couldn't save it. Your answer is still here."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  const show = async (asked: boolean) => {
    if (writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null); setMode("idle");
    try {
      let current = await askRewrite(attempt.id, asked, newRequestId(), controller.signal);
      if (controller.signal.aborted) return;
      for (let i = 0; current.state === "queued" && i < REWRITE_POLLS; i++) {
        setRewrite(current);
        await waitForRewrite(controller.signal);
        if (controller.signal.aborted) return;
        current = (await getRewrite(attempt.id, controller.signal)) ?? current;
      }
      if (!controller.signal.aborted) setRewrite(current);
    } catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? failure.message : "Couldn't get a better version."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <div ref={contentRef} className="repair-answer">
    {tried && <p className="muted">You've improved this answer; your new version is in the list.</p>}
    {mode === "idle" && <div ref={triggerRef} className="card-actions">
      <Button type="button" variant="outline" disabled={busy} onClick={() => setMode("improve")}>Improve this answer</Button>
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
        <textarea rows={6} disabled={busy} value={answer} onChange={(e) => { if (e.target.value === attempt.answer) draft.clear(); else draft.setValue({ base: attempt.answer, answer: e.target.value, requestId: newRequestId() }); setError(null); }} />
      </Field>
      <div className="card-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!answer.trim() || answer === attempt.answer}>Save improved answer</Button>
        <Button type="button" disabled={busy} onClick={() => setMode("idle")}>Cancel</Button>
        {answer !== attempt.answer && <Button disabled={busy} onClick={() => { draft.clear(); setMode("idle"); setError(null); }}>Discard improved draft</Button>}
      </div>
      <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until saved." : draft.recovered && answer !== attempt.answer ? "Recovered your unfinished improved answer." : draft.status === "saved" ? "Improved answer draft saved on this device." : ""}</p>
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
