import { useCallback, useEffect, useId, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import {
  ApiError, createWorkshop, getWorkshop, listWorkshops, newRequestId, retryWorkshopReview, selfCheckWorkshop, submitWorkshopStep, workshopAction,
  workshopHint, workshopReference,
} from "../../api/client";
import type { CheckResult, Workshop, WorkshopStep, WorkshopSubmission } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";

const RESULT_LABEL: Record<CheckResult, string> = { met: "Met", partly: "Partly", not_met: "Not met" };
const KIND_LABEL: Record<WorkshopSubmission["kind"], string> = { paste: "Pasted code", file: "File", diff: "Diff" };
const MAX_FILE = 50_000;
const POLL_MS = 1500;
const POLLS = 40;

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

  const load = useCallback(async () => {
    setError(null);
    try {
      const found = await listWorkshops(workspaceId);
      setItems(found);
      setOpenId((current) => current ?? found.find((w) => w.state === "active")?.id ?? null);
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load your workshops."); }
  }, [workspaceId]);
  useEffect(() => { void load(); }, [load]);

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
    <NewWorkshopForm workspaceId={workspaceId} onCreated={(made) => { replace(made); setOpenId(made.id); }} />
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
function useWaiting(workshop: Workshop, onChange: (next: Workshop) => void) {
  const waiting = workshop.state === "preparing" || workshop.steps.some((s) => s.submissions.some((sub) => sub.state === "queued"));
  const polls = useRef(0);
  useEffect(() => {
    if (!waiting || polls.current >= POLLS) return;
    const timer = setTimeout(() => {
      polls.current += 1;
      getWorkshop(workshop.id).then(onChange, () => undefined);
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [waiting, workshop, onChange]);
}

function WorkshopDetail({ workshop, onChange }: { workshop: Workshop; onChange: (next: Workshop) => void }) {
  const [error, setError] = useState<string | null>(null);
  useWaiting(workshop, onChange);
  const run = async (work: () => Promise<Workshop>) => {
    setError(null);
    try { onChange(await work()); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Try again."); }
  };

  return <article className="card workshop" aria-label={workshop.title}>
    <p className="eyebrow">{progress(workshop)}{workshop.origin === "owner" ? " · Your own steps" : ""}</p>
    <h3>{workshop.title}</h3>
    {workshop.brief && <p className="muted">{workshop.brief}</p>}
    {workshop.state === "preparing" && <p role="status">Planning the steps…</p>}
    {workshop.state === "no_model" && <p role="status">No model is connected, so nothing was planned. Try again later, or start one with your own steps.</p>}
    {workshop.state === "rejected" && <p role="status">The plan written didn't pass its checks, so it isn't shown.</p>}
    {(workshop.state === "no_model" || workshop.state === "rejected") && <div className="card-actions">
      <Button type="button" variant="outline" onClick={() => void run(() => workshopAction(workshop.id, "retry", newRequestId()))}>Try again</Button>
    </div>}
    {workshop.state === "finished" && <p role="status"><strong>Finished.</strong> Every step's checks are met.</p>}
    <ol className="workshop-steps">{workshop.steps.map((step) => <li key={step.id} className={`workshop-step step-${step.state}`}>
      {step.state === "current" ? <CurrentStep step={step} run={run} />
        : <details>
          <summary>{step.title} <small className="muted">· {step.state === "done" ? "Done" : "Not yet"}</small></summary>
          <p>{step.task}</p>
          <Checks step={step} />
          {step.reference && <Reference text={step.reference} />}
          {step.submissions.map((s) => <SubmissionView key={s.id} step={step} submission={s} run={run} />)}
        </details>}
    </li>)}</ol>
    {error && <p className="field-error" role="alert">{error}</p>}
    <div className="card-actions">
      <Button type="button" onClick={() => void run(() => workshopAction(workshop.id, "archive", newRequestId()))}>Archive</Button>
    </div>
  </article>;
}

function Checks({ step }: { step: WorkshopStep }) {
  return <ul className="plain-list workshop-checks" aria-label="Acceptance checks">{step.checks.map((check) => <li key={check}>☐ {check}</li>)}</ul>;
}

function Reference({ text }: { text: string }) {
  return <div className="exercise-expected" aria-label="Reference"><strong>Reference:</strong> <pre className="attempt-answer">{text}</pre></div>;
}

function CurrentStep({ step, run }: { step: WorkshopStep; run: (work: () => Promise<Workshop>) => Promise<void> }) {
  const [askingReference, setAskingReference] = useState(false);
  const waiting = step.submissions.some((s) => s.state === "queued");
  const next = step.hints_used < step.hints_total ? ["a nudge", "a pointer", "a worked step"][step.hints_used] : null;

  return <section aria-label={`Step ${step.ordinal}: ${step.title}`} className="current-step">
    <h4>Step {step.ordinal}: {step.title}</h4>
    <p className="exercise-prompt">{step.task}</p>
    <Checks step={step} />
    {step.hints.map((hint) => <p key={hint.level} className="exercise-hint"><strong>{hint.level}:</strong> {hint.text}</p>)}
    <div className="card-actions">
      {next && <Button type="button" onClick={() => void run(() => workshopHint(step.id, newRequestId()))}>Show {next}</Button>}
      {step.has_reference && !step.reference && !askingReference && <Button type="button" onClick={() => setAskingReference(true)}>See the reference</Button>}
    </div>
    {step.hints_used > 0 && <p className="muted">Hints used: {step.hints_used} of {step.hints_total}. They show in the review.</p>}
    {askingReference && !step.reference && <div className="confirm-row" role="group" aria-label="Before you see the reference">
      <p>It's usually shown once you finish the step. Seeing it now is recorded with this step.</p>
      <div className="card-actions">
        <Button type="button" variant="outline" onClick={() => setAskingReference(false)}>Keep going</Button>
        <Button type="button" onClick={() => void run(() => workshopReference(step.id, newRequestId())).then(() => setAskingReference(false))}>Show it</Button>
      </div>
    </div>}
    {step.reference && <Reference text={step.reference} />}
    {step.submissions.map((s) => <SubmissionView key={s.id} step={step} submission={s} run={run} />)}
    {!waiting && <SubmitForm step={step} run={run} />}
  </section>;
}

function SubmitForm({ step, run }: { step: WorkshopStep; run: (work: () => Promise<Workshop>) => Promise<void> }) {
  const [content, setContent] = useState("");
  const [kind, setKind] = useState<WorkshopSubmission["kind"]>("paste");
  const [filename, setFilename] = useState<string | null>(null);
  const [requestId, setRequestId] = useState(newRequestId);
  const [busy, setBusy] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);

  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    setFileError(null);
    if (!file) return;
    const text = await file.text();
    if (text.length > MAX_FILE) { setFileError("That file is too long. Paste the part for this step instead."); return; }
    setContent(text); setFilename(file.name); setKind(file.name.endsWith(".diff") || file.name.endsWith(".patch") ? "diff" : "file"); setRequestId(newRequestId());
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!content.trim() || busy) return;
    setBusy(true);
    await run(() => submitWorkshopStep(step.id, { content, kind, filename: kind === "paste" ? null : filename }, requestId));
    setBusy(false);
  };

  return <form className="correct-form workshop-submit" onSubmit={submit}>
    <Field label="Your work for this step" hint="Paste code or a diff, or choose a file. It's read and reviewed; nothing runs it.">
      <textarea rows={8} value={content} spellCheck={false} onChange={(e) => { setContent(e.target.value); setRequestId(newRequestId()); }} />
    </Field>
    <div className="field-row">
      <Field label="It's"><select value={kind} onChange={(e) => { setKind(e.target.value as WorkshopSubmission["kind"]); setRequestId(newRequestId()); }}>
        <option value="paste">Pasted code</option><option value="diff">A diff</option><option value="file">A file</option>
      </select></Field>
      <Field label="Or choose a file" error={fileError ?? undefined}><input type="file" accept=".java,.kt,.py,.ts,.tsx,.js,.go,.sql,.yml,.yaml,.xml,.json,.md,.txt,.diff,.patch" onChange={(e) => void pick(e)} /></Field>
    </div>
    <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!content.trim()}>Submit for review</Button></div>
  </form>;
}

function SubmissionView({ step, submission, run }: { step: WorkshopStep; submission: WorkshopSubmission; run: (work: () => Promise<Workshop>) => Promise<void> }) {
  const [met, setMet] = useState<boolean[]>(() => step.checks.map(() => false));
  const label = `${KIND_LABEL[submission.kind]}${submission.filename ? ` · ${submission.filename}` : ""}`;
  return <div className="feedback workshop-submission" aria-label={`Submission: ${label}`}>
    <p className="mark-head"><strong>{label}</strong><span className="evidence">Work submitted · not run</span>{submission.hints_used > 0 && <span className="muted"> · {submission.hints_used} hint{submission.hints_used === 1 ? "" : "s"}</span>}</p>
    <details><summary>Show what you submitted</summary><pre className="attempt-answer" tabIndex={0}>{submission.content}</pre></details>
    {submission.state === "queued" && <p role="status">Reviewing…</p>}
    {(submission.state === "no_model" || submission.state === "rejected") && <>
      <p role="status">{submission.state === "no_model" ? "No model is connected to review it. Tick the checks yourself:" : "The review written didn't quote your work properly, so it isn't shown. Tick the checks yourself, or try again:"}</p>
      <fieldset className="assumption-checks">
        <legend className="sr-only">Which checks does it meet?</legend>
        {step.checks.map((check, i) => <label key={check}>
          <input type="checkbox" checked={met[i]} onChange={(e) => setMet((current) => current.map((v, j) => (j === i ? e.target.checked : v)))} /> {check}
        </label>)}
      </fieldset>
      <div className="card-actions">
        <Button type="button" variant="outline" onClick={() => void run(() => selfCheckWorkshop(submission.id, met, newRequestId()))}>Save my check</Button>
        <Button type="button" onClick={() => void run(() => retryWorkshopReview(submission.id, newRequestId()))}>Try the review again</Button>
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
  const [title, setTitle] = useState("");
  const [brief, setBrief] = useState("");
  const [own, setOwn] = useState(false);
  const [steps, setSteps] = useState([{ title: "", task: "", checks: "" }]);
  const [requestId, setRequestId] = useState(newRequestId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const touch = () => setRequestId(newRequestId());
  const ownSteps = steps.map((s) => ({ title: s.title.trim(), task: s.task.trim(), checks: s.checks.split("\n").map((c) => c.trim()).filter(Boolean) }));
  const ready = title.trim() && (!own || ownSteps.every((s) => s.title && s.task && s.checks.length));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true); setError(null);
    try {
      const made = await createWorkshop(workspaceId, { title: title.trim(), brief: brief.trim(), ...(own ? { steps: ownSteps } : {}) }, requestId);
      setTitle(""); setBrief(""); setSteps([{ title: "", task: "", checks: "" }]); setRequestId(newRequestId());
      onCreated(made);
      if (disclosure.current) disclosure.current.open = false;
      summary.current?.focus();
    } catch (failure) { setError(failure instanceof ApiError ? `${failure.message} What you wrote is still here.` : "Couldn't start it. What you wrote is still here."); }
    finally { setBusy(false); }
  };

  return <details ref={disclosure} className="card workshop-create feature-disclosure">
    <summary ref={summary}>Start a workshop</summary>
    <form className="correct-form" onSubmit={submit}>
      <fieldset className="feature-form-group">
      <legend className="sr-only">Project brief</legend>
      <Field label="What do you want to build?"><input value={title} maxLength={200} placeholder="A rate limiter in Spring Boot" onChange={(e) => { setTitle(e.target.value); touch(); }} /></Field>
      <Field label="Anything it should cover (optional)"><textarea rows={2} value={brief} maxLength={2000} onChange={(e) => { setBrief(e.target.value); touch(); }} /></Field>
      </fieldset>
      <label className="check"><input type="checkbox" checked={own} onChange={(e) => { setOwn(e.target.checked); touch(); }} /> I'll write the steps myself</label>
      {own && steps.map((step, i) => <fieldset key={i} className="own-step">
        <legend>Step {i + 1}</legend>
        <Field label="Step title"><input value={step.title} maxLength={120} onChange={(e) => { setSteps((c) => c.map((s, j) => (j === i ? { ...s, title: e.target.value } : s))); touch(); }} /></Field>
        <Field label="What to build"><textarea rows={2} value={step.task} onChange={(e) => { setSteps((c) => c.map((s, j) => (j === i ? { ...s, task: e.target.value } : s))); touch(); }} /></Field>
        <Field label="Checks" hint="One per line. Each should be something you can confirm by reading the code."><textarea rows={3} value={step.checks} onChange={(e) => { setSteps((c) => c.map((s, j) => (j === i ? { ...s, checks: e.target.value } : s))); touch(); }} /></Field>
      </fieldset>)}
      {own && steps.length < 8 && <Button type="button" onClick={() => { setSteps((c) => [...c, { title: "", task: "", checks: "" }]); touch(); }}>Add a step</Button>}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!ready}>{own ? "Start it" : "Plan it with me"}</Button></div>
    </form>
  </details>;
}
