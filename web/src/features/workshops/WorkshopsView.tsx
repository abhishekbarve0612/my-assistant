import { useCallback, useEffect, useId, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import {
  ApiError, createWorkshop, getWorkshop, listWorkshops, newRequestId, retryWorkshopReview, selfCheckWorkshop, submitWorkshopStep, workshopAction,
  workshopHint, workshopReference,
} from "../../api/client";
import type { CheckResult, Workshop, WorkshopStep, WorkshopSubmission } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Dialog } from "../../ui/Dialog";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { EditorLink } from "../editors/EditorLink";

const RESULT_LABEL: Record<CheckResult, string> = { met: "Met", partly: "Partly", not_met: "Not met" };
const KIND_LABEL: Record<WorkshopSubmission["kind"], string> = { paste: "Pasted code", file: "File", diff: "Diff" };
const MAX_FILE = 50_000;
const POLL_MS = 1500;
const POLLS = 40;

interface StepDraft { title: string; task: string; checks: string }
interface ProjectDraft { title: string; brief: string; own: boolean; steps: StepDraft[]; requestId: string }
interface SubmissionDraft { content: string; kind: WorkshopSubmission["kind"]; filename: string | null; requestId: string }
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object";
const validProject = (value: unknown): value is ProjectDraft => object(value) && typeof value.title === "string" && typeof value.brief === "string" && typeof value.own === "boolean"
  && typeof value.requestId === "string" && !!value.requestId && Array.isArray(value.steps) && value.steps.length > 0 && value.steps.length <= 8
  && value.steps.every((step) => object(step) && typeof step.title === "string" && typeof step.task === "string" && typeof step.checks === "string");
const validSubmission = (value: unknown): value is SubmissionDraft => object(value) && typeof value.content === "string" && ["paste", "file", "diff"].includes(String(value.kind))
  && (value.filename === null || typeof value.filename === "string") && typeof value.requestId === "string" && !!value.requestId;

/**
 * Workshops: a small project built step by step. Each step has acceptance checks, three hints
 * of rising strength that count when used, and a reference kept back until the step is done
 * or he asks. Submissions are read and reviewed, never run.
 */
export function WorkshopsView({ workspaceId }: { workspaceId: string }) {
  const headingId = useId();
  const [items, setItems] = useState<Workshop[] | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reader = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setError(null);
    try {
      const found = await listWorkshops(workspaceId, controller.signal);
      if (controller.signal.aborted) return;
      setItems(found);
      setOpenId((current) => current ?? found.find((w) => w.state === "active")?.id ?? null);
    } catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? failure.message : "Couldn't load your workshops."); }
  }, [workspaceId]);
  useEffect(() => { void load(); return () => reader.current?.abort(); }, [load]);

  const replace = (next: Workshop) => setItems((current) => {
    if (!current) return [next];
    const list = current.some((w) => w.id === next.id) ? current.map((w) => (w.id === next.id ? next : w)) : [next, ...current];
    return list.filter((w) => w.state !== "archived");
  });
  const open = items?.find((w) => w.id === openId) ?? null;

  return <section className="page workshops" aria-labelledby={headingId}>
    <header className="page-header">
      <h2 id={headingId}>Workshops</h2>
      <p className="muted">Build something small, one step at a time. Your work is read and reviewed against each step's checks; nothing runs it.</p>
    </header>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {!items && !error && <Loading />}
    <NewWorkshopForm workspaceId={workspaceId} onCreated={(made) => { reader.current?.abort(); replace(made); setOpenId(made.id); }} />
    {items?.length === 0 && <EmptyState title="No workshops yet">Start with a small project, then build and review it one step at a time.</EmptyState>}
    <div className="workshop-layout">
      <div className="workshop-list">
        {!!items?.length && <><h3 className="column-label">Your workshops</h3><ul className="plain-list" aria-label="Your workshops">{items.map((w) => <li key={w.id}>
          <button type="button" className="workshop-link" aria-current={w.id === openId ? "true" : undefined} onClick={() => setOpenId(w.id)}>
            <span>{w.title}</span><small>{progress(w)}</small>
          </button>
        </li>)}</ul></>}
      </div>
      {open && <WorkshopDetail key={open.id} workshop={open} onChange={replace} />}
    </div>
  </section>;
}

function progress(workshop: Workshop): string {
  if (workshop.state === "preparing") return "Planning…";
  if (workshop.state === "no_model") return "Not planned: no model";
  if (workshop.state === "rejected") return "Plan failed its checks";
  if (workshop.state === "finished") return "Finished";
  const done = workshop.steps.filter((s) => s.state === "done").length;
  return `Step ${Math.min(done + 1, workshop.steps.length)} of ${workshop.steps.length}`;
}

/** Keeps the workshop fresh while the plan or a review is still being written. */
function useWaiting(workshop: Workshop, onChange: (next: Workshop) => void, paused: boolean) {
  const waiting = workshop.state === "preparing" || workshop.steps.some((s) => s.submissions.some((sub) => sub.state === "queued"));
  const polls = useRef(0);
  const stage = workshop.state === "preparing" ? `plan:${workshop.id}` : workshop.steps.flatMap((step) => step.submissions.filter((sub) => sub.state === "queued").map((sub) => sub.id)).join(":");
  const previousStage = useRef(stage);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (previousStage.current !== stage) { previousStage.current = stage; polls.current = 0; setProblem(null); }
    if (!waiting) { setProblem(null); return; }
    if (paused) return;
    if (polls.current >= POLLS) { setProblem("Automatic status checks have paused. The background work may still be running; recheck its status without submitting again."); return; }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      polls.current += 1;
      void getWorkshop(workshop.id, controller.signal).then((next) => { if (!controller.signal.aborted) { setProblem(null); onChange(next); } }, () => {
        if (!controller.signal.aborted) setProblem("Couldn't check the workshop's background status. Recheck it without submitting your work again.");
      });
    }, POLL_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [waiting, stage, workshop, onChange, paused]);
  return problem;
}

export function WorkshopDetail({ workshop, onChange }: { workshop: Workshop; onChange: (next: Workshop) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [archive, setArchive] = useState(false);
  const archiveRequest = useRef(newRequestId());
  const locked = busy || uncertain;
  const pending = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const waitingProblem = useWaiting(workshop, onChange, busy);
  const run = async (work: () => Promise<Workshop>, recheck = false): Promise<boolean> => {
    if (pending.current || uncertain && !recheck) return false;
    pending.current = true; setBusy(true); setError(null);
    try { const next = await work(); if (mounted.current) { setUncertain(false); onChange(next); } return true; }
    catch (failure) { if (mounted.current) {
      setUncertain(!(failure instanceof ApiError) || failure.code === "offline" || failure.status >= 500);
      setError(failure instanceof ApiError ? failure.message : "Couldn't confirm that change. Refresh the workshop before retrying.");
    } return false; }
    finally { pending.current = false; if (mounted.current) setBusy(false); }
  };

  return <article className="card workshop" aria-label={workshop.title}>
    <p className="eyebrow">{progress(workshop)}{workshop.origin === "owner" ? " · Your own steps" : ""}</p>
    <h3>{workshop.title}</h3>
    {workshop.brief && <p className="muted">{workshop.brief}</p>}
    <EditorLink kind="workshop" targetId={workshop.id} blocked={locked} onChecked={async () => { await run(() => getWorkshop(workshop.id), true); }} />
    {workshop.state === "preparing" && <p role="status">Planning the steps…</p>}
    {workshop.state === "no_model" && <p role="status">No model is connected, so nothing was planned. Try again later, or start one with your own steps.</p>}
    {workshop.state === "rejected" && <p role="status">The plan written didn't pass its checks, so it isn't shown.</p>}
    {(workshop.state === "no_model" || workshop.state === "rejected") && <div className="card-actions">
      <Button type="button" variant="outline" disabled={locked} onClick={() => void run(() => workshopAction(workshop.id, "retry", newRequestId()))}>Try again</Button>
    </div>}
    {workshop.state === "finished" && <p role="status"><strong>Finished.</strong> Every step's checks are met.</p>}
    <ol className="workshop-steps">{workshop.steps.map((step) => <li key={step.id} className={`workshop-step step-${step.state}`}>
      {step.state === "current" ? <CurrentStep step={step} run={run} busy={locked} />
        : <details>
          <summary>{step.title} <small className="muted">· {step.state === "done" ? "Done" : "Not yet"}</small></summary>
          <p>{step.task}</p>
          <Checks step={step} />
          {step.reference && <Reference text={step.reference} />}
          {step.submissions.map((s) => <SubmissionView key={s.id} step={step} submission={s} run={run} busy={locked} />)}
        </details>}
    </li>)}</ol>
    {error && !archive && <p className="field-error" role="alert">{error}</p>}
    {uncertain && !archive && <p className="muted">Recheck saved workshop status before another change. Your submission draft is kept.</p>}
    <Notice notice={waitingProblem ? { message: waitingProblem, action: { label: "Retry workshop status", run: () => void run(() => getWorkshop(workshop.id), true) } } : null} />
    <div className="card-actions">
      <Button type="button" disabled={locked} onClick={() => { archiveRequest.current = newRequestId(); setArchive(true); }}>Archive</Button>
      <Button type="button" variant="outline" busy={busy} onClick={() => void run(() => getWorkshop(workshop.id), true)}>Refresh workshop</Button>
    </div>
    {archive && <Dialog title={`Archive ${workshop.title}?`} busy={busy} onClose={() => { if (!busy) setArchive(false); }}>
      <p>This hides the workshop from your active list. Its steps and submitted work remain stored.</p>
      {error && <Notice notice={{ message: error }} />}
      <div className="form-actions"><Button variant="outline" disabled={busy} onClick={() => setArchive(false)}>Cancel</Button>
        {uncertain && <Button variant="outline" busy={busy} onClick={() => void run(() => getWorkshop(workshop.id), true)}>Recheck workshop</Button>}
        <Button variant="primary" busy={busy} disabled={uncertain} onClick={() => void run(() => workshopAction(workshop.id, "archive", archiveRequest.current))}>Archive workshop</Button>
      </div>
    </Dialog>}
  </article>;
}

function Checks({ step }: { step: WorkshopStep }) {
  return <ul className="plain-list workshop-checks" aria-label="Acceptance checks">{step.checks.map((check) => <li key={check}>☐ {check}</li>)}</ul>;
}

function Reference({ text }: { text: string }) {
  return <div className="exercise-expected" aria-label="Reference"><strong>Reference:</strong> <pre className="attempt-answer">{text}</pre></div>;
}

function CurrentStep({ step, run, busy }: { step: WorkshopStep; run: (work: () => Promise<Workshop>) => Promise<boolean>; busy: boolean }) {
  const [askingReference, setAskingReference] = useState(false);
  const waiting = step.submissions.some((s) => s.state === "queued");
  const next = step.hints_used < step.hints_total ? ["a nudge", "a pointer", "a worked step"][step.hints_used] : null;

  return <section aria-label={`Step ${step.ordinal}: ${step.title}`} className="current-step">
    <h4>Step {step.ordinal}: {step.title}</h4>
    <p className="exercise-prompt">{step.task}</p>
    <Checks step={step} />
    {step.hints.map((hint) => <p key={hint.level} className="exercise-hint"><strong>{hint.level}:</strong> {hint.text}</p>)}
    <div className="card-actions">
      {next && <Button type="button" disabled={busy} onClick={() => void run(() => workshopHint(step.id, newRequestId()))}>Show {next}</Button>}
      {step.has_reference && !step.reference && !askingReference && <Button type="button" disabled={busy} onClick={() => setAskingReference(true)}>See the reference</Button>}
    </div>
    {step.hints_used > 0 && <p className="muted">Hints used: {step.hints_used} of {step.hints_total}. They show in the review.</p>}
    {askingReference && !step.reference && <div className="confirm-row" role="group" aria-label="Before you see the reference">
      <p>It's usually shown once you finish the step. Seeing it now is recorded with this step.</p>
      <div className="card-actions">
        <Button type="button" variant="outline" disabled={busy} onClick={() => setAskingReference(false)}>Keep going</Button>
        <Button type="button" disabled={busy} onClick={() => void run(() => workshopReference(step.id, newRequestId())).then((saved) => { if (saved) setAskingReference(false); })}>Show it</Button>
      </div>
    </div>}
    {step.reference && <Reference text={step.reference} />}
    {step.submissions.map((s) => <SubmissionView key={s.id} step={step} submission={s} run={run} busy={busy} />)}
    {!waiting && <SubmitForm step={step} run={run} disabled={busy} />}
  </section>;
}

function SubmitForm({ step, run, disabled }: { step: WorkshopStep; run: (work: () => Promise<Workshop>) => Promise<boolean>; disabled: boolean }) {
  const initial = useRef<SubmissionDraft>({ content: "", kind: "paste", filename: null, requestId: newRequestId() });
  const draft = useStoredDraft(`workshop-submission:${step.id}`, initial.current, validSubmission);
  const { content, kind, filename, requestId } = draft.value;
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const readingVersion = useRef(0);
  const pending = useRef(false);
  const locked = busy || disabled || reading;
  useEffect(() => () => { ++readingVersion.current; }, []);
  const edit = (patch: Partial<Pick<SubmissionDraft, "content" | "kind" | "filename">>) => {
    if (pending.current) return;
    ++readingVersion.current;
    draft.setValue((current) => ({ ...current, ...patch, requestId: newRequestId() }));
  };
  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]; event.target.value = "";
    setFileError(null);
    if (!file || pending.current) return;
    if (file.size > MAX_FILE * 4) { setFileError("That file is too long. Paste the part for this step instead."); return; }
    const version = ++readingVersion.current; setReading(true);
    try {
      const text = await file.text();
      if (version !== readingVersion.current) return;
      if (text.length > MAX_FILE) { setFileError("That file is too long. Paste the part for this step instead."); return; }
      draft.setValue({ content: text, filename: file.name, kind: /\.(diff|patch)$/i.test(file.name) ? "diff" : "file", requestId: newRequestId() });
    } catch { if (version === readingVersion.current) setFileError("Couldn't read that file. Your existing work is kept; paste it or choose another file."); }
    finally { if (version === readingVersion.current) setReading(false); }
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!content.trim() || pending.current || locked) return;
    if (content.length > MAX_FILE) { setFileError("Use at most 50,000 characters for this step."); return; }
    pending.current = true; setBusy(true);
    try { if (await run(() => submitWorkshopStep(step.id, { content, kind, filename: kind === "paste" ? null : filename }, requestId))) draft.clear(); }
    finally { pending.current = false; setBusy(false); }
  };
  return <form className="correct-form workshop-submit" noValidate onSubmit={(event) => void submit(event)}>
    <Field label="Your work for this step" hint="Paste code or a diff, or choose a file. It's read and reviewed; nothing runs it.">
      <textarea rows={8} disabled={locked} value={content} spellCheck={false} onChange={(e) => edit({ content: e.target.value })} />
    </Field>
    <div className="field-row">
      <Field label="It's"><select disabled={locked} value={kind} onChange={(e) => edit({ kind: e.target.value as WorkshopSubmission["kind"] })}><option value="paste">Pasted code</option><option value="diff">A diff</option><option value="file">A file</option></select></Field>
      <Field label="Or choose a file" error={fileError ?? undefined}><input type="file" disabled={locked} accept=".java,.kt,.py,.ts,.tsx,.js,.go,.sql,.yml,.yaml,.xml,.json,.md,.txt,.diff,.patch" onChange={(e) => void pick(e)} /></Field>
    </div>
    {reading && <Loading label="Reading selected file…" />}
    <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={disabled || reading || !content.trim()}>Submit for review</Button>{content && <Button disabled={locked} onClick={() => draft.clear()}>Discard submission draft</Button>}</div>
    <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until submitted." : draft.recovered && content ? "Recovered your unfinished submission." : draft.status === "saved" ? "Submission draft saved on this device." : "Unfinished work recovers on this device until submitted or discarded."}</p>
  </form>;
}

function SubmissionView({ step, submission, run, busy }: { step: WorkshopStep; submission: WorkshopSubmission; run: (work: () => Promise<Workshop>) => Promise<boolean>; busy: boolean }) {
  const [met, setMet] = useState<boolean[]>(() => step.checks.map(() => false));
  const label = `${KIND_LABEL[submission.kind]}${submission.filename ? ` · ${submission.filename}` : ""}`;
  return <div className="feedback workshop-submission" aria-label={`Submission: ${label}`}>
    <p className="mark-head"><strong>{label}</strong><span className="evidence">Work submitted · not run</span>{submission.hints_used > 0 && <span className="muted"> · {submission.hints_used} hint{submission.hints_used === 1 ? "" : "s"}</span>}</p>
    <details><summary>Show what you submitted</summary><pre className="attempt-answer" tabIndex={0}>{submission.content}</pre></details>
    {submission.state === "queued" && <p role="status">Reviewing…</p>}
    {(submission.state === "no_model" || submission.state === "rejected") && <>
      <p role="status">{submission.state === "no_model" ? "No model is connected to review it. Tick the checks yourself:" : "The review written didn't quote your work properly, so it isn't shown. Tick the checks yourself, or try again:"}</p>
      <fieldset className="assumption-checks" disabled={busy}>
        <legend className="sr-only">Which checks does it meet?</legend>
        {step.checks.map((check, i) => <label key={check}>
          <input type="checkbox" checked={met[i]} onChange={(e) => setMet((current) => current.map((v, j) => (j === i ? e.target.checked : v)))} /> {check}
        </label>)}
      </fieldset>
      <div className="card-actions">
        <Button type="button" variant="outline" disabled={busy} onClick={() => void run(() => selfCheckWorkshop(submission.id, met, newRequestId()))}>Save my check</Button>
        <Button type="button" disabled={busy} onClick={() => void run(() => retryWorkshopReview(submission.id, newRequestId()))}>Try the review again</Button>
      </div>
    </>}
    {submission.summary && <p>{submission.summary}</p>}
    {submission.results.length > 0 && <ul className="plain-list exercise-marks" aria-label="Checks">{submission.results.map((r) => <li key={r.index}>
      <span className={`mark-kind result-${r.result === "met" ? "correct" : r.result === "not_met" ? "wrong" : "partly"}`}>{RESULT_LABEL[r.result]}</span> {step.checks[r.index]}
      {r.quote && <> · <q>{r.quote}</q></>}{r.message && <> · {r.message}</>}
    </li>)}</ul>}
    {submission.state === "self_checked" && <p className="muted">You checked this yourself.</p>}
  </div>;
}

function NewWorkshopForm({ workspaceId, onCreated }: { workspaceId: string; onCreated: (workshop: Workshop) => void }) {
  const disclosure = useRef<HTMLDetailsElement>(null);
  const summary = useRef<HTMLElement>(null);
  const initial = useRef<ProjectDraft>({ title: "", brief: "", own: false, steps: [{ title: "", task: "", checks: "" }], requestId: newRequestId() });
  const draft = useStoredDraft(`workshop-new:${workspaceId}`, initial.current, validProject);
  const { title, brief, own, steps, requestId } = draft.value;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const writer = useRef<AbortController | null>(null);
  useEffect(() => () => writer.current?.abort(), []);
  const edit = (patch: Partial<Pick<ProjectDraft, "title" | "brief" | "own">>) => { if (!writer.current) draft.setValue((current) => ({ ...current, ...patch, requestId: newRequestId() })); };
  const setTitle = (value: string) => edit({ title: value });
  const setBrief = (value: string) => edit({ brief: value });
  const setOwn = (value: boolean) => edit({ own: value });
  const setSteps = (update: StepDraft[] | ((current: StepDraft[]) => StepDraft[])) => { if (!writer.current) draft.setValue((current) => ({ ...current, steps: typeof update === "function" ? update(current.steps) : update, requestId: newRequestId() })); };
  const ownSteps = steps.map((s) => ({ title: s.title.trim(), task: s.task.trim(), checks: s.checks.split("\n").map((c) => c.trim()).filter(Boolean) }));
  const ready = title.trim() && (!own || ownSteps.every((s) => s.title && s.task && s.checks.length));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null);
    try {
      const made = await createWorkshop(workspaceId, { title: title.trim(), brief: brief.trim(), ...(own ? { steps: ownSteps } : {}) }, requestId, controller.signal);
      if (controller.signal.aborted) return;
      draft.clear();
      onCreated(made);
      if (disclosure.current) disclosure.current.open = false;
      summary.current?.focus();
    } catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? `${failure.message} What you wrote is still here.` : "Couldn't start it. What you wrote is still here."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <details ref={disclosure} className="card workshop-create feature-disclosure" open={draft.recovered && !!(title || brief || own) || undefined}>
    <summary ref={summary}>Start a workshop</summary>
    <form className="correct-form" noValidate onSubmit={submit}>
      <fieldset className="feature-form-group" disabled={busy}>
      <legend className="sr-only">Project brief</legend>
      <Field label="What do you want to build?"><input value={title} maxLength={200} placeholder="A rate limiter in Spring Boot" onChange={(e) => { setTitle(e.target.value); }} /></Field>
      <Field label="Anything it should cover (optional)"><textarea rows={2} value={brief} maxLength={2000} onChange={(e) => { setBrief(e.target.value); }} /></Field>
      </fieldset>
      <label className="check"><input type="checkbox" disabled={busy} checked={own} onChange={(e) => { setOwn(e.target.checked); }} /> I'll write the steps myself</label>
      {own && steps.map((step, i) => <fieldset key={i} className="own-step" disabled={busy}>
        <legend>Step {i + 1}</legend>
        <Field label="Step title"><input value={step.title} maxLength={120} onChange={(e) => { setSteps((c) => c.map((s, j) => (j === i ? { ...s, title: e.target.value } : s))); }} /></Field>
        <Field label="What to build"><textarea rows={2} value={step.task} onChange={(e) => { setSteps((c) => c.map((s, j) => (j === i ? { ...s, task: e.target.value } : s))); }} /></Field>
        <Field label="Checks" hint="One per line. Each should be something you can confirm by reading the code."><textarea rows={3} value={step.checks} onChange={(e) => { setSteps((c) => c.map((s, j) => (j === i ? { ...s, checks: e.target.value } : s))); }} /></Field>
      </fieldset>)}
      {own && steps.length < 8 && <Button type="button" disabled={busy} onClick={() => { setSteps((c) => [...c, { title: "", task: "", checks: "" }]); }}>Add a step</Button>}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!ready}>{own ? "Start it" : "Plan it with me"}</Button>{(title || brief || own) && <Button disabled={busy} onClick={() => { draft.clear(); setError(null); }}>Discard workshop draft</Button>}</div>
      <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until saved." : draft.recovered && (title || brief || own) ? "Recovered your unfinished workshop brief." : draft.status === "saved" ? "Workshop brief saved on this device." : "Unfinished workshop briefs recover on this device."}</p>
    </form>
  </details>;
}
