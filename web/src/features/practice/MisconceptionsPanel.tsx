import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import {
  addMisconception, ApiError, decideMisconception, getExercise, listExercises, listMisconceptions, mergeMisconceptions, newRequestId, requestExercise, rewordMisconception,
} from "../../api/client";
import type { Exercise, Misconception } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Loading, Notice } from "../../ui/Notice";
import { ExerciseCard } from "./ExerciseCard";

const LIVE = new Set(["open", "repairing"]);

/** Open an existing preparation; a missing item never starts replacement work. */
export function PreparedExercise({ workspaceId, exerciseId }: { workspaceId: string; exerciseId: string }) {
  const [exercise, setExercise] = useState<Exercise | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true; setLoading(true); setError(null); setExercise(null);
    getExercise(exerciseId).then((found) => {
      if (!live) return;
      if (found.id !== exerciseId || found.workspace_id !== workspaceId || found.state === "retired") setError("The prepared exercise isn't available in this workspace. No replacement was created.");
      else setExercise(found);
    }).catch((failure) => {
      if (live) setError(failure instanceof ApiError && ["not_found", "route_missing"].includes(failure.code) ? "The prepared exercise isn't available in this workspace. No replacement was created." : "Couldn't open the prepared exercise. Your other practice is still available.");
    }).finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [workspaceId, exerciseId, version]);
  return <section className="today-section" aria-label="Prepared exercise"><h3>Prepared exercise</h3>
    {loading && <Loading label="Opening prepared exercise…" />}
    {error && <Notice notice={{ message: error, action: { label: "Retry prepared exercise", run: () => setVersion((v) => v + 1) } }} />}
    {exercise && <ExerciseCard key={exercise.id} exercise={exercise} onChange={setExercise} />}
  </section>;
}

/**
 * Mistakes that keep coming back. The assistant proposes one only from two or more of his own
 * answers, quoted; nothing is open until he says so. Two correct answers without hints, on
 * different days, mark it fixed.
 */
export function MisconceptionsPanel({ workspaceId, targetId = null, selectedExerciseId = null }: { workspaceId: string; targetId?: string | null; selectedExerciseId?: string | null }) {
  const [items, setItems] = useState<Misconception[] | null>(null);
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [found, made] = await Promise.all([listMisconceptions(workspaceId), listExercises(workspaceId)]);
      setItems(targetId ? found.filter((i) => i.id === targetId) : found); setExercises(made.filter((e) => e.target.kind === "misconception")); setError(null);
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load your mistakes."); }
  }, [workspaceId, targetId]);
  useEffect(() => { void load(); }, [load]);

  const replace = (next: Misconception) => setItems((current) => current?.map((i) => (i.id === next.id ? next : i)) ?? null);
  const proposed = items?.filter((i) => i.state === "proposed") ?? [];
  const live = items?.filter((i) => LIVE.has(i.state)) ?? [];
  const fixed = items?.filter((i) => i.state === "resolved") ?? [];

  return <section className="today-section" aria-label="Mistakes that keep coming back">
    <h3>Mistakes that keep coming back</h3>
    {targetId && items?.length === 0 && <p role="status">The cited misconception isn't available in this workspace.</p>}
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {items && !proposed.length && !live.length && <p className="muted">Nothing repeating yet. When the same mistake shows up in two of your answers, it's suggested here for you to confirm.</p>}
    {proposed.length > 0 && <ul className="card-list single">{proposed.map((item) => <li key={item.id}>
      <ProposalCard item={item} onChange={replace} />
    </li>)}</ul>}
    {live.length > 0 && <ul className="card-list single">{live.map((item) => <li key={item.id}>
      <LiveCard item={item} others={[...proposed, ...live].filter((i) => i.id !== item.id)}
        exercise={exercises.find((e) => e.target.id === item.id && e.state !== "retired")}
        selectedExerciseId={selectedExerciseId}
        onChange={() => void load()} />
    </li>)}</ul>}
    {fixed.length > 0 && <details open={targetId ? true : undefined}>
      <summary>Fixed ({fixed.length})</summary>
      <ul className="plain-list">{fixed.map((item) => <li key={item.id}>{item.statement}</li>)}</ul>
    </details>}
    <AddForm workspaceId={workspaceId} onAdded={(item) => setItems((current) => [item, ...(current ?? [])])} />
  </section>;
}

function Evidence({ item }: { item: Misconception }) {
  if (!item.evidence.length) return null;
  return <ul className="plain-list misconception-evidence" aria-label="Where it showed up">{item.evidence.map((e) => <li key={`${e.kind}:${e.id}`}>
    <q>{e.quote}</q> <span className="muted">— {e.label}</span>
  </li>)}</ul>;
}

function ProposalCard({ item, onChange }: { item: Misconception; onChange: (item: Misconception) => void }) {
  const inputId = useId();
  const [rewording, setRewording] = useState(false);
  const [statement, setStatement] = useState(item.statement);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (change: () => Promise<Misconception>) => {
    setBusy(true); setError(null);
    try { onChange(await change()); setRewording(false); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(false); }
  };
  return <article className="card misconception" aria-label={item.statement}>
    <p className="eyebrow">Suggested from {item.evidence.length} of your answers</p>
    <h4>{item.statement}</h4>
    <Evidence item={item} />
    {rewording
      ? <form className="inline-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (statement.trim()) void run(() => rewordMisconception(item.id, statement.trim())); }}>
        <label htmlFor={inputId} className="sr-only">In your words</label>
        <input id={inputId} value={statement} maxLength={300} onChange={(e) => setStatement(e.target.value)} />
        <Button type="submit" variant="outline" busy={busy} disabled={!statement.trim()}>Save</Button>
      </form>
      : <div className="card-actions">
        <Button type="button" variant="primary" disabled={busy} onClick={() => void run(() => decideMisconception(item.id, "accept"))}>Yes, that's me</Button>
        <Button type="button" disabled={busy} onClick={() => setRewording(true)}>Reword</Button>
        <Button type="button" disabled={busy} onClick={() => void run(() => decideMisconception(item.id, "dismiss"))}>Not right</Button>
      </div>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}

function LiveCard({ item, others, exercise, selectedExerciseId, onChange }: { item: Misconception; others: Misconception[]; exercise?: Exercise; selectedExerciseId?: string | null; onChange: () => void }) {
  const selectId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mergeWith, setMergeWith] = useState("");
  const run = async (change: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await change(); onChange(); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't do that. Try again."); }
    finally { setBusy(false); }
  };
  const { fixed_days: done, needed_days: needed } = item.progress;
  const unfinished = exercise && exercise.state !== "graded" ? exercise : undefined;
  return <article className="card misconception" aria-label={item.statement}>
    <p className="eyebrow">{item.state === "repairing" ? "Working on it" : "Open"}{item.topic ? ` · ${item.topic}` : ""}</p>
    <h4>{item.statement}</h4>
    <p className="muted">Clean days: {done} of {needed}. Correct answers without a hint, on {needed} different days, mark it fixed.</p>
    <Evidence item={item} />
    {!unfinished && <div className="card-actions">
      <Button type="button" variant="primary" disabled={busy} onClick={() => void run(() => requestExercise("misconception", item.id, false, newRequestId()))}>Practise this</Button>
      <Button type="button" disabled={busy} onClick={() => void run(() => requestExercise("misconception", item.id, true, newRequestId()))}>Teach it back</Button>
      <Button type="button" disabled={busy} onClick={() => void run(() => decideMisconception(item.id, "resolve"))}>It's fixed</Button>
    </div>}
    {exercise && (exercise.id === selectedExerciseId ? <p className="muted">This exercise is open above.</p> : <ExerciseCard exercise={exercise} onChange={(next) => { if (next.state === "graded") onChange(); }} />)}
    {others.length > 0 && <details>
      <summary>Same as another one?</summary>
      <div className="inline-form">
        <label htmlFor={selectId} className="sr-only">Merge with</label>
        <select id={selectId} value={mergeWith} onChange={(e) => setMergeWith(e.target.value)}>
          <option value="">Choose one…</option>
          {others.map((o) => <option key={o.id} value={o.id}>{o.statement}</option>)}
        </select>
        <Button type="button" variant="outline" disabled={!mergeWith || busy} onClick={() => void run(() => mergeMisconceptions(item.id, mergeWith))}>Merge into this</Button>
      </div>
    </details>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}

function AddForm({ workspaceId, onAdded }: { workspaceId: string; onAdded: (item: Misconception) => void }) {
  const statementId = useId();
  const [statement, setStatement] = useState("");
  const [requestId, setRequestId] = useState(newRequestId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!statement.trim()) return;
    setBusy(true); setError(null);
    try { onAdded(await addMisconception(workspaceId, statement.trim(), "", requestId)); setStatement(""); setRequestId(newRequestId()); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't add it."); }
    finally { setBusy(false); }
  };
  return <details>
    <summary>Add one yourself</summary>
    <form className="inline-form" onSubmit={submit}>
      <label htmlFor={statementId} className="sr-only">What do you keep getting wrong?</label>
      <input id={statementId} placeholder="What do you keep getting wrong?" maxLength={300} value={statement} onChange={(e) => setStatement(e.target.value)} />
      <Button type="submit" variant="outline" busy={busy} disabled={!statement.trim()}>Add</Button>
    </form>
    {error && <p className="field-error" role="alert">{error}</p>}
  </details>;
}
