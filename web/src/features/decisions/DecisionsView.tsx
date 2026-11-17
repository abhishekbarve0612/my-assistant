import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, listDecisions, newRequestId, reviewDecision, saveDecision } from "../../api/client";
import type { Decision } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { useOwnerTime } from "../today/useLocalDate";

const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean);

const DRAFT_FIELDS = ["question", "options", "chosen", "assumptions", "expected", "experiment", "reviewOn"] as const;
type DecisionFields = typeof DRAFT_FIELDS[number];
type DecisionDraft = Record<DecisionFields, string> & { requestId: string };
const validDraft = (value: unknown): value is DecisionDraft => !!value && typeof value === "object" && [...DRAFT_FIELDS, "requestId"].every((key) => key in value && typeof (value as Record<string, unknown>)[key] === "string");
interface ReviewDraft { base: string; outcome: string; held: boolean[]; requestId: string }
const validReview = (value: unknown): value is ReviewDraft => !!value && typeof value === "object" && "base" in value && typeof value.base === "string" && "outcome" in value && typeof value.outcome === "string"
  && "held" in value && Array.isArray(value.held) && value.held.every((flag) => typeof flag === "boolean") && "requestId" in value && typeof value.requestId === "string" && !!value.requestId;

/**
 * The decision journal: learning, career and project choices, with the assumptions behind
 * them. A review date becomes a to-do that morning; reviewing records what happened and which
 * assumptions held.
 */
export function DecisionsView({ workspaceId }: { workspaceId: string }) {
  const headingId = useId();
  const [items, setItems] = useState<Decision[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reader = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setError(null);
    try { const found = await listDecisions(workspaceId, controller.signal); if (!controller.signal.aborted) setItems(found); }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? failure.message : "Couldn't load your decisions."); }
  }, [workspaceId]);
  useEffect(() => { void load(); return () => reader.current?.abort(); }, [load]);

  const replace = (next: Decision) => setItems((current) => current?.map((d) => (d.id === next.id ? next : d)) ?? null);
  const open = items?.filter((d) => d.state === "decided") ?? [];
  const reviewed = items?.filter((d) => d.state === "reviewed") ?? [];

  return <section className="page decisions" aria-labelledby={headingId}>
    <header className="page-header">
      <h2 id={headingId}>Decision journal</h2>
      <p className="muted">Write down a choice with what you're assuming, then look back on a date you pick. A Thinking partner conversation can help you think it through first.</p>
    </header>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {!items && !error && <Loading />}
    <DecisionForm workspaceId={workspaceId} onSaved={(made) => { reader.current?.abort(); setItems((current) => [made, ...(current ?? []).filter((item) => item.id !== made.id)]); }} />
    {items?.length === 0 && <EmptyState title="No decisions yet">Your first one will appear here, with its review date.</EmptyState>}
    {open.length > 0 && <section className="today-section" aria-label="Waiting for a review">
      <h3>Waiting for a review</h3>
      <ul className="card-list single">{open.map((d) => <li key={d.id}><DecisionCard decision={d} onChange={replace} /></li>)}</ul>
    </section>}
    {reviewed.length > 0 && <section className="today-section" aria-label="Reviewed">
      <h3>Reviewed</h3>
      <ul className="card-list single">{reviewed.map((d) => <li key={d.id}><DecisionCard decision={d} onChange={replace} /></li>)}</ul>
    </section>}
  </section>;
}

function DecisionForm({ workspaceId, onSaved }: { workspaceId: string; onSaved: (decision: Decision) => void }) {
  const disclosure = useRef<HTMLDetailsElement>(null);
  const summary = useRef<HTMLElement>(null);
  const ownerTime = useOwnerTime();
  const initial = useRef<DecisionDraft>({ question: "", options: "", chosen: "", assumptions: "", expected: "", experiment: "", reviewOn: "", requestId: newRequestId() });
  const draft = useStoredDraft(`decision-new:${workspaceId}`, initial.current, validDraft);
  const { question, options, chosen, assumptions, expected, experiment, reviewOn, requestId } = draft.value;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const writer = useRef<AbortController | null>(null);
  useEffect(() => () => writer.current?.abort(), []);
  const edit = (key: DecisionFields) => (value: string) => {
    if (writer.current) return;
    const next = { ...draft.value, [key]: value, requestId: newRequestId() };
    if (key === "options" && !lines(value).includes(next.chosen)) next.chosen = "";
    if (DRAFT_FIELDS.every((field) => !next[field])) draft.clear(); else draft.setValue(next);
    setError(null);
  };
  const choices = [...new Set(lines(options))];
  const ready = question.trim() && choices.includes(chosen) && lines(assumptions).length > 0;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null);
    try {
      const made = await saveDecision(workspaceId, {
        question: question.trim(), options: choices, chosen, assumptions: lines(assumptions), expected: expected.trim(),
        experiment: experiment.trim(), review_on: reviewOn || null,
      }, requestId, controller.signal);
      if (controller.signal.aborted) return;
      draft.clear();
      onSaved(made);
      if (disclosure.current) disclosure.current.open = false;
      summary.current?.focus();
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof ApiError ? `${failure.message} What you wrote is still here.` : "Couldn't confirm it was saved. What you wrote is still here.");
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <details ref={disclosure} className="card decision-form-card feature-disclosure" open={draft.recovered && DRAFT_FIELDS.some((key) => !!draft.value[key]) || undefined}>
    <summary ref={summary}>Write down a decision</summary>
    <form className="correct-form" noValidate onSubmit={submit}>
      <fieldset className="feature-form-group" disabled={busy}>
      <legend>The choice</legend>
      <Field label="What are you deciding?"><input value={question} maxLength={300} onChange={(e) => edit("question")(e.target.value)} /></Field>
      <Field label="Options" hint="One per line."><textarea rows={3} value={options} onChange={(e) => edit("options")(e.target.value)} /></Field>
      <Field label="Your choice"><select value={chosen} onChange={(e) => edit("chosen")(e.target.value)} disabled={!choices.length}>
        <option value="">{choices.length ? "Pick one" : "Write the options first"}</option>
        {choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
      </select></Field>
      </fieldset>
      <fieldset className="feature-form-group" disabled={busy}>
      <legend>What you're counting on</legend>
      <Field label="What you're assuming" hint="One per line. You'll say later which ones held."><textarea rows={3} value={assumptions} onChange={(e) => edit("assumptions")(e.target.value)} /></Field>
      <Field label="What you expect to happen"><textarea rows={2} value={expected} maxLength={1000} onChange={(e) => edit("expected")(e.target.value)} /></Field>
      </fieldset>
      <fieldset className="feature-form-group feature-form-pair" disabled={busy}>
      <legend>Follow through</legend>
      <Field label="A small experiment to test it (optional)"><input value={experiment} maxLength={1000} onChange={(e) => edit("experiment")(e.target.value)} /></Field>
      <Field label="Review on (optional)" hint="It becomes a to-do that morning."><input type="date" value={reviewOn} min={ownerTime.today ?? undefined} onChange={(e) => edit("reviewOn")(e.target.value)} /></Field>
      </fieldset>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!ready}>Save decision</Button>
        {DRAFT_FIELDS.some((key) => !!draft.value[key]) && <Button disabled={busy} onClick={() => { draft.clear(); setError(null); }}>Discard decision draft</Button>}
      </div>
      <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until saved." : draft.recovered && DRAFT_FIELDS.some((key) => !!draft.value[key]) ? "Recovered your unfinished decision." : draft.status === "saved" ? "Decision draft saved on this device." : "Unfinished decisions recover on this device until saved or discarded."}</p>
    </form>
  </details>;
}

function DecisionCard({ decision, onChange }: { decision: Decision; onChange: (decision: Decision) => void }) {
  const base = JSON.stringify(decision.assumptions.map((item) => item.text));
  const initial = useRef<ReviewDraft>({ base, outcome: "", held: decision.assumptions.map(() => true), requestId: newRequestId() });
  if (initial.current.base !== base) initial.current = { base, outcome: "", held: decision.assumptions.map(() => true), requestId: newRequestId() };
  const draft = useStoredDraft(`decision-review:${decision.id}`, initial.current, validReview);
  const matches = draft.value.base === base && draft.value.held.length === decision.assumptions.length;
  const value = matches ? draft.value : initial.current;
  const { outcome, held } = value;
  const dirty = !!outcome || held.some((flag) => !flag);
  const [reviewing, setReviewing] = useState(draft.recovered && matches && dirty && decision.state === "decided");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const writer = useRef<AbortController | null>(null);
  useEffect(() => () => writer.current?.abort(), []);
  useEffect(() => {
    if (!matches) { draft.clear(); setError("The assumptions changed. Your earlier review draft was not applied."); }
    else if (decision.state === "reviewed" && dirty) draft.clear();
  }, [base, decision.state]);
  const editReview = (patch: Partial<Pick<ReviewDraft, "outcome" | "held">>) => {
    if (writer.current) return;
    const next = { ...value, ...patch, requestId: newRequestId() };
    if (!next.outcome && next.held.every(Boolean)) draft.clear(); else draft.setValue(next);
    setError(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!outcome.trim() || writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null);
    try {
      const saved = await reviewDecision(decision.id, outcome.trim(), held, value.requestId, controller.signal);
      if (controller.signal.aborted) return;
      draft.clear(); onChange(saved); setReviewing(false);
    }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? failure.message : "Couldn't confirm the review was saved. Your draft is kept."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <article className="card decision" aria-label={decision.question}>
    <p className="eyebrow">{decision.state === "reviewed" ? "Reviewed" : decision.review_on ? `Review on ${decision.review_on}` : "No review date"}</p>
    <h4>{decision.question}</h4>
    <p><strong>Chose:</strong> {decision.chosen}{decision.options.length > 1 && <span className="muted"> (over {decision.options.filter((o) => o !== decision.chosen).join(", ")})</span>}</p>
    <div className="decision-assumptions"><p className="eyebrow">Assumptions</p>
    <ul className="plain-list" aria-label="Assumptions">{decision.assumptions.map((a) => <li key={a.text}>
      {a.held === null ? "" : a.held ? "✓ " : "✗ "}{a.text}{a.held === false && <span className="muted"> (didn't hold)</span>}
    </li>)}</ul></div>
    {decision.expected && <p><strong>Expected:</strong> {decision.expected}</p>}
    {decision.experiment && <p><strong>Experiment:</strong> {decision.experiment}</p>}
    {decision.outcome && <p><strong>What happened:</strong> {decision.outcome}</p>}
    {decision.state === "decided" && !reviewing && <div className="card-actions"><Button type="button" variant="outline" onClick={() => setReviewing(true)}>Review it</Button></div>}
    {reviewing && <form className="correct-form" noValidate onSubmit={submit}>
      <Field label="What happened?"><textarea rows={3} disabled={busy} value={outcome} maxLength={1000} onChange={(e) => editReview({ outcome: e.target.value })} /></Field>
      <fieldset className="assumption-checks" disabled={busy}>
        <legend>Which assumptions held?</legend>
        {decision.assumptions.map((a, i) => <label key={a.text}>
          <input type="checkbox" checked={held[i]} onChange={(e) => editReview({ held: held.map((v, j) => j === i ? e.target.checked : v) })} /> {a.text}
        </label>)}
      </fieldset>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="card-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!outcome.trim()}>Save review</Button>
        <Button type="button" disabled={busy} onClick={() => setReviewing(false)}>Cancel</Button>
        {dirty && <Button disabled={busy} onClick={() => { draft.clear(); setReviewing(false); setError(null); }}>Discard review draft</Button>}
      </div>
      <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until saved." : draft.recovered && dirty ? "Recovered your unfinished review." : dirty ? "Review draft saved on this device. Closing it keeps the draft." : ""}</p>
    </form>}
  </article>;
}
