import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, listDecisions, newRequestId, reviewDecision, saveDecision } from "../../api/client";
import type { Decision } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { localDate } from "../today/useLocalDate";

const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean);

/**
 * The decision journal: learning, career and project choices, with the assumptions behind
 * them. A review date becomes a to-do that morning; reviewing records what happened and which
 * assumptions held.
 */
export function DecisionsView({ workspaceId }: { workspaceId: string }) {
  const headingId = useId();
  const [items, setItems] = useState<Decision[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try { setItems(await listDecisions(workspaceId)); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load your decisions."); }
  }, [workspaceId]);
  useEffect(() => { void load(); }, [load]);

  const replace = (next: Decision) => setItems((current) => current?.map((d) => (d.id === next.id ? next : d)) ?? null);
  const open = items?.filter((d) => d.state === "decided") ?? [];
  const reviewed = items?.filter((d) => d.state === "reviewed") ?? [];

  return <section className="page decisions" aria-labelledby={headingId}>
    <header className="page-header">
      <h2 id={headingId}>Decision journal</h2>
      <p className="muted">Write down a choice with what you're assuming, then look back on a date you pick. A Thinking partner thread can help you think it through first.</p>
    </header>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {!items && !error && <Loading />}
    <DecisionForm workspaceId={workspaceId} onSaved={(made) => setItems((current) => [made, ...(current ?? [])])} />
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
  const [question, setQuestion] = useState("");
  const [options, setOptions] = useState("");
  const [chosen, setChosen] = useState("");
  const [assumptions, setAssumptions] = useState("");
  const [expected, setExpected] = useState("");
  const [experiment, setExperiment] = useState("");
  const [reviewOn, setReviewOn] = useState("");
  const [requestId, setRequestId] = useState(newRequestId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const edit = (set: (value: string) => void) => (value: string) => { set(value); setRequestId(newRequestId()); };
  const choices = lines(options);
  const ready = question.trim() && choices.includes(chosen) && lines(assumptions).length > 0;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true); setError(null);
    try {
      const made = await saveDecision(workspaceId, {
        question: question.trim(), options: choices, chosen, assumptions: lines(assumptions), expected: expected.trim(),
        experiment: experiment.trim(), review_on: reviewOn || null,
      }, requestId);
      for (const set of [setQuestion, setOptions, setChosen, setAssumptions, setExpected, setExperiment, setReviewOn]) set("");
      setRequestId(newRequestId());
      onSaved(made);
      if (disclosure.current) disclosure.current.open = false;
      summary.current?.focus();
    } catch (failure) {
      setError(failure instanceof ApiError ? `${failure.message} What you wrote is still here.` : "Couldn't save it. What you wrote is still here.");
    } finally { setBusy(false); }
  };

  return <details ref={disclosure} className="card decision-form-card feature-disclosure">
    <summary ref={summary}>Write down a decision</summary>
    <form className="correct-form" onSubmit={submit}>
      <fieldset className="feature-form-group">
      <legend>The choice</legend>
      <Field label="What are you deciding?"><input value={question} maxLength={300} onChange={(e) => edit(setQuestion)(e.target.value)} /></Field>
      <Field label="Options" hint="One per line."><textarea rows={3} value={options} onChange={(e) => edit(setOptions)(e.target.value)} /></Field>
      <Field label="Your choice"><select value={chosen} onChange={(e) => edit(setChosen)(e.target.value)} disabled={!choices.length}>
        <option value="">{choices.length ? "Pick one" : "Write the options first"}</option>
        {choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
      </select></Field>
      </fieldset>
      <fieldset className="feature-form-group">
      <legend>What you're counting on</legend>
      <Field label="What you're assuming" hint="One per line. You'll say later which ones held."><textarea rows={3} value={assumptions} onChange={(e) => edit(setAssumptions)(e.target.value)} /></Field>
      <Field label="What you expect to happen"><textarea rows={2} value={expected} maxLength={1000} onChange={(e) => edit(setExpected)(e.target.value)} /></Field>
      </fieldset>
      <fieldset className="feature-form-group feature-form-pair">
      <legend>Follow through</legend>
      <Field label="A small experiment to test it (optional)"><input value={experiment} maxLength={1000} onChange={(e) => edit(setExperiment)(e.target.value)} /></Field>
      <Field label="Review on (optional)" hint="It becomes a to-do that morning."><input type="date" value={reviewOn} min={localDate()} onChange={(e) => edit(setReviewOn)(e.target.value)} /></Field>
      </fieldset>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!ready}>Save decision</Button></div>
    </form>
  </details>;
}

function DecisionCard({ decision, onChange }: { decision: Decision; onChange: (decision: Decision) => void }) {
  const [reviewing, setReviewing] = useState(false);
  const [outcome, setOutcome] = useState("");
  const [held, setHeld] = useState<boolean[]>(() => decision.assumptions.map(() => true));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!outcome.trim()) return;
    setBusy(true); setError(null);
    try { onChange(await reviewDecision(decision.id, outcome.trim(), held, newRequestId())); setReviewing(false); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save the review."); }
    finally { setBusy(false); }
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
    {reviewing && <form className="correct-form" onSubmit={submit}>
      <Field label="What happened?"><textarea rows={3} value={outcome} maxLength={1000} onChange={(e) => setOutcome(e.target.value)} /></Field>
      <fieldset className="assumption-checks">
        <legend>Which assumptions held?</legend>
        {decision.assumptions.map((a, i) => <label key={a.text}>
          <input type="checkbox" checked={held[i]} onChange={(e) => setHeld((current) => current.map((v, j) => (j === i ? e.target.checked : v)))} /> {a.text}
        </label>)}
      </fieldset>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="card-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!outcome.trim()}>Save review</Button>
        <Button type="button" onClick={() => setReviewing(false)}>Cancel</Button>
      </div>
    </form>}
  </article>;
}
