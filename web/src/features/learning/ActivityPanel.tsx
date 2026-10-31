import { useEffect, useRef, useState } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { rejectedMutation } from "../../api/errors";
import { actOnActivity, getActivity, type Activity, type ActivityCommand, type Answer } from "../../api/learningActivities";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import "./learning-companion.css";

interface Draft { answer: Answer; pending: ActivityCommand | null }
const validDraft = (value: unknown): value is Draft => !!value && typeof value === "object" && "answer" in value && "pending" in value;
const initial = (run: Activity): Answer => run.kind === "order" ? (run.items ?? []).map(i => i.id) : run.kind === "complete_diagram" ? {} : "";

/** Key this component by run ID. Drafts and uncertain commands belong to that exact activity. */
export function ActivityPanel({ run, onChange }: { run: Activity; onChange: (run: Activity) => void }) {
  const draft = useStoredDraft<Draft>(`activity:${run.id}`, { answer: initial(run), pending: null }, validDraft);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false); const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  useEffect(() => {
    if (run.state === "preparing" || draft.value.pending) return;
    const answer = draft.value.answer;
    if (run.kind === "order" && !Array.isArray(answer) ||
        run.kind === "complete_diagram" && (typeof answer !== "object" || Array.isArray(answer))) {
      draft.setValue(p => ({ ...p, answer: initial(run) }));
    }
  }, [run.kind, run.state, draft.value.answer, draft.value.pending, draft.setValue]);
  useEffect(() => {
    if (run.review_status !== "pending" && run.state !== "preparing") return;
    const controller = new AbortController();
    const timer = setInterval(() => { void getActivity(run.id, controller.signal).then(next => { if (!controller.signal.aborted) onChange(next); }).catch(() => {}); }, 4000);
    return () => { clearInterval(timer); controller.abort(); };
  }, [run.id, run.review_status, run.state, onChange]);
  const send = async (command: ActivityCommand) => {
    if (busy) return; setBusy(true); setError(null);
    draft.setValue(previous => ({ ...previous, pending: command }));
    try {
      const next = await actOnActivity(run.id, command);
      if (!live.current) return;
      draft.setValue(previous => ({ ...previous, pending: null })); onChange(next);
    } catch (failure) {
      if (!live.current) return;
      const stale = failure instanceof ApiError && ["stale_revision", "conflict"].includes(failure.code);
      if (rejectedMutation(failure)) draft.setValue(p => ({ ...p, pending: null }));
      setConflict(stale); setError(stale ? "This activity changed. Reload its saved state; your draft will stay here." : rejectedMutation(failure) ? failure.message : "Couldn't confirm this action. Your answer is kept here. Retry the same action to check whether it saved.");
    } finally { if (live.current) setBusy(false); }
  };
  const action = (type: ActivityCommand["action"]["type"], value?: Answer) => void send({ action: { type, ...(value === undefined ? {} : { value }) }, expected_revision: run.revision, request_id: newRequestId() });
  const reload = async () => { setBusy(true); try { const next = await getActivity(run.id); if (live.current) { onChange(next); draft.setValue(p => ({ ...p, pending: null })); setConflict(false); setError(null); } } catch { if (live.current) setError("Couldn't reload. Your answer is still kept here."); } finally { if (live.current) setBusy(false); } };
  const editable = !busy && !draft.value.pending && !["submitted", "ended", "paused", "preparing"].includes(run.state);
  const setAnswer = (answer: Answer) => draft.setValue(p => ({ ...p, answer }));
  const order = Array.isArray(draft.value.answer) ? draft.value.answer : [];
  const move = (index: number, delta: number) => { const next = [...order]; [next[index], next[index + delta]] = [next[index + delta], next[index]]; setAnswer(next); };
  const diagram = typeof draft.value.answer === "object" && !Array.isArray(draft.value.answer) ? draft.value.answer : {};
  const text = typeof draft.value.answer === "string" || typeof draft.value.answer === "number" ? String(draft.value.answer) : "";
  return <section className="companion-activity" aria-label="Learning activity" aria-busy={busy}>
    <p className="eyebrow">A small attempt · {run.kind.replaceAll("_", " ")}</p><h3>{run.prompt}</h3>
    <p className="muted">Hints and revealed answers stay part of this attempt's record. You can keep chatting without completing it.</p>
    {run.problem && <Notice notice={{ message: run.problem }} />}
    {run.state === "preparing" && <p role="status">Preparing this activity. Your conversation is still available.</p>}
    {!["submitted", "ended", "preparing"].includes(run.state) && <fieldset disabled={!editable} className="companion-answer"><legend>Your answer</legend>
      {run.kind === "choose" ? run.choices?.map(choice => <label className="companion-choice" key={choice.id}><input type="radio" name={`choice-${run.id}`} value={choice.id} checked={draft.value.answer === choice.id} onChange={() => setAnswer(choice.id)} />{choice.text}</label>)
        : run.kind === "order" ? <ol>{order.map((item, index) => <li key={item}><span>{run.items?.find(i => i.id === item)?.text ?? item}</span><div className="form-actions"><Button disabled={!editable || index === 0} aria-label={`Move ${run.items?.find(i => i.id === item)?.text ?? item} up`} onClick={() => move(index, -1)}>Up</Button><Button disabled={!editable || index === order.length - 1} aria-label={`Move ${run.items?.find(i => i.id === item)?.text ?? item} down`} onClick={() => move(index, 1)}>Down</Button></div></li>)}</ol>
        : run.kind === "complete_diagram" ? <>{run.edges?.length ? <p className="muted">Connections: {run.edges.map(e => `${e.from} → ${e.to}`).join("; ")}</p> : null}{run.nodes?.map(node => <Field key={node.id} label={node.text}><input value={diagram[node.id] ?? ""} maxLength={600} onChange={e => setAnswer({ ...diagram, [node.id]: e.target.value })} /></Field>)}</>
        : run.kind === "predict" && run.prediction_type === "boolean" ? <Field label="Your prediction"><select value={typeof draft.value.answer === "boolean" ? String(draft.value.answer) : ""} onChange={e => setAnswer(e.target.value === "" ? "" : e.target.value === "true")}><option value="">Choose your prediction</option><option value="true">True</option><option value="false">False</option></select></Field>
        : run.kind === "predict" ? <Field label={`Your prediction${run.unit ? ` (${run.unit})` : ""}`}><input type="number" step="any" value={text} onChange={e => setAnswer(e.target.value)} /></Field>
        : <Field label="Explain in your own words"><textarea value={text} rows={4} maxLength={4000} onChange={e => setAnswer(e.target.value)} /></Field>}
    </fieldset>}
    {run.hints.map((hint, i) => <p className="callout" key={i}>Hint {i + 1}: {hint}</p>)}
    {run.revealed_answer !== undefined && <div className="callout"><strong>Answer shown</strong><p>{typeof run.revealed_answer === "object" ? JSON.stringify(run.revealed_answer) : String(run.revealed_answer)}</p></div>}
    {run.feedback && <div className="callout" role="status"><strong>{run.feedback.outcome === "right" ? "This answer checks out" : "Feedback on this attempt"}</strong><p>{run.feedback.text}</p><p className="muted">{run.feedback.rubric} · {run.feedback.origin === "model" ? "AI review" : "Checked activity"}. This attempt alone does not establish mastery.</p></div>}
    {run.review_status && <p role="status">{run.review_status === "pending" ? "Your answer is saved; review is pending." : "Your answer is saved for self-review. No checked grade is available."}</p>}
    {draft.status === "unavailable" && <Notice tone="info" notice={{ message: "Browser storage is unavailable. Keep this page open to retain your draft." }} />}
    {error && <Notice notice={{ message: error, ...(conflict ? { action: { label: "Reload activity", run: () => void reload() } } : draft.value.pending ? { action: { label: "Retry unconfirmed action", run: () => void send(draft.value.pending!) } } : {}) }} />}
    <div className="form-actions">
      {editable && <Button variant="primary" disabled={run.prediction_type === "boolean" ? typeof draft.value.answer !== "boolean" : run.kind === "choose" && !text || !["order", "complete_diagram", "choose"].includes(run.kind) && !text.trim()} onClick={() => action("submit", run.kind === "predict" && run.prediction_type !== "boolean" ? Number(text) : draft.value.answer)}>Save answer</Button>}
      {editable && run.hints_remaining > 0 && <Button onClick={() => action("hint")}>Give me a hint</Button>}
      {editable && run.revealed_answer === undefined && <Button onClick={() => action("reveal")}>Show answer</Button>}
      {editable && <Button onClick={() => action("pause")}>Pause activity</Button>}
      {run.state === "paused" && !draft.value.pending && <Button disabled={busy} onClick={() => action("resume")}>Resume activity</Button>}
      {draft.value.pending && !error && !busy && <Button onClick={() => void send(draft.value.pending!)}>Retry unconfirmed action</Button>}
    </div>
  </section>;
}
