import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { listLabs, listLabRuns, runLab, type Lab, type LabInput, type LabRun } from "../../api/labs";
import { readDraft, useStoredDraft } from "../../drafts";
import { Link, navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { LabResult } from "./LabResult";
import recordedOutputLabels from "../../api/labOutputLabels.json";
import "./labs.css";
// Label/unit metadata from the checked backend catalog; no computed values are shipped here.
// Older servers and recorded demo catalogues may omit metadata; retain their checked labels.
const outputLabels: Record<string, Record<string, { label: string; unit: string }>> = recordedOutputLabels;

const labPath = paths.lab;
export function LabsPanel({ workspaceId, labId = null, runId = null }: { workspaceId: string; labId?: string | null; runId?: string | null }) {
  const [catalog, setCatalog] = useState<Lab[] | null>(null); const [error, setError] = useState(false); const [version, setVersion] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setCatalog(null); setError(false);
    listLabs(controller.signal).then((items) => { if (!controller.signal.aborted) setCatalog(items); }, () => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [version]);
  const lab = catalog?.find((l) => l.id === labId);
  return <section className="today-section lab-panel" aria-label="Scenario labs">
    <h3>Scenario labs</h3><p>Predict a result, then change a scenario's settings and compute it. These models use fixed rules and stated assumptions, without a model call.</p>
    {error ? <Notice notice={{ message: "Couldn't load scenario labs.", action: { label: "Retry labs", run: () => setVersion((v) => v + 1) } }} /> : catalog === null ? <Loading label="Loading scenario labs…" /> : <>
      <Field label="Scenario lab"><select value={labId ?? ""} onChange={(e) => navigate(labPath(workspaceId, e.target.value))}><option value="">Choose a lab</option>{labId && !lab && <option value={labId}>Unavailable lab</option>}{Array.from(new Set(catalog.map((l) => l.topic))).map((topic) => <optgroup key={topic} label={topic}>{catalog.filter((l) => l.topic === topic).map((l) => <option key={l.id} value={l.id}>{l.title}</option>)}</optgroup>)}</select></Field>
      {labId && !lab && <p role="status">This lab isn't available. Choose another lab explicitly.</p>}
      {lab && <LabRunner key={`${workspaceId}:${lab.id}`} workspaceId={workspaceId} lab={lab} runId={runId} />}
    </>}
  </section>;
}

interface Draft { values: Record<string, string>; output: string; guess: string; predict: boolean; pending: LabInput | null }
const record = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const valid = (v: unknown): v is Draft => record(v) && record(v.values) && Object.values(v.values).every((n) => typeof n === "string") && typeof v.output === "string" && typeof v.guess === "string" && typeof v.predict === "boolean" && (v.pending === null || record(v.pending) && record(v.pending.params) && Object.values(v.pending.params).every((n) => typeof n === "number" && Number.isFinite(n)) && typeof v.pending.workspace_id === "string" && typeof v.pending.request_id === "string" && (v.pending.prediction === undefined || record(v.pending.prediction) && typeof v.pending.prediction.output === "string" && typeof v.pending.prediction.value === "number" && Number.isFinite(v.pending.prediction.value)));
function LabRunner({ workspaceId, lab, runId }: { workspaceId: string; lab: Lab; runId: string | null }) {
  const initial: Draft = { values: Object.fromEntries(lab.params.map((p) => [p.key, String(p.default)])), output: lab.predictable[0] ?? "", guess: "", predict: lab.predictable.length > 0, pending: null };
  const draftKey = `lab:${workspaceId}:${lab.id}`;
  const draft = useStoredDraft<Draft>(draftKey, initial, valid); const latest = useRef(draft); latest.current = draft;
  const [busy, setBusy] = useState(false); const writer = useRef<AbortController | null>(null);
  const [error, setError] = useState<string | null>(null); const [errors, setErrors] = useState<Record<string, string>>({});
  const [result, setResult] = useState<LabRun | null>(null); const [fingerprint, setFingerprint] = useState("");
  const [runs, setRuns] = useState<LabRun[] | null>(null); const [historyError, setHistoryError] = useState(false);
  const historyReader = useRef<AbortController | null>(null);
  const form = useRef<HTMLFormElement | null>(null);
  const loadHistory = useCallback(async () => {
    historyReader.current?.abort(); const controller = new AbortController(); historyReader.current = controller; setHistoryError(false);
    try { const all = await listLabRuns(lab.id, controller.signal); if (!controller.signal.aborted) setRuns(all.filter((r) => r.workspace_id === workspaceId)); }
    catch { if (!controller.signal.aborted) setHistoryError(true); }
  }, [workspaceId, lab.id]);
  useEffect(() => { void loadHistory(); return () => { writer.current?.abort(); historyReader.current?.abort(); }; }, [loadHistory]);
  const locked = busy || draft.value.pending !== null;
  const inputFingerprint = JSON.stringify({ ...draft.value, pending: null });
  const predictionLabel = lab.outputs?.[draft.value.output] ?? outputLabels[lab.id]?.[draft.value.output];
  const update = (patch: Partial<Draft>) => { draft.setValue((d) => ({ ...d, ...patch })); setErrors({}); };
  const send = async (payload: LabInput) => {
    if (writer.current) return;
    const persisted = readDraft(draftKey, valid);
    if (persisted && (JSON.stringify(persisted) !== JSON.stringify(latest.current.value) || persisted.pending && persisted.pending.request_id !== payload.request_id)) {
      latest.current.setValue(persisted);
      setError("Newer run settings from another tab were loaded. Review them before running or checking their original receipt.");
      return;
    }
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null);
    const before = latest.current.value; const sentFingerprint = JSON.stringify({ ...before, pending: null });
    latest.current.setValue({ ...before, pending: payload });
    const clearOwnReceipt = () => {
      const saved = readDraft(draftKey, valid);
      if (saved?.pending?.request_id === payload.request_id) latest.current.setValue({ ...saved, pending: null });
    };
    try {
      const saved = await runLab(lab.id, payload, controller.signal);
      if (controller.signal.aborted) return;
      setResult(saved); setFingerprint(sentFingerprint); clearOwnReceipt(); void loadHistory();
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) { clearOwnReceipt(); setError(e.message); }
      else setError("Couldn't confirm the run. Check the original run before changing its settings. Nothing will be resent automatically.");
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault(); if (locked) return;
    const found: Record<string, string> = {}; const params: Record<string, number> = {};
    for (const p of lab.params) {
      const raw = draft.value.values[p.key] ?? ""; const n = Number(raw);
      if (!raw.trim() || !Number.isFinite(n) || n < p.minimum || n > p.maximum || p.integer && !Number.isInteger(n)) found[p.key] = `Enter ${p.integer ? "a whole number" : "a number"} from ${p.minimum} to ${p.maximum}.`;
      else params[p.key] = n;
    }
    if (draft.value.predict && (!draft.value.guess.trim() || !Number.isFinite(Number(draft.value.guess)) || !lab.predictable.includes(draft.value.output))) found.guess = "Enter a finite prediction for a listed output before running.";
    if (draft.value.predict && !predictionLabel) found.guess = "This output's units aren't documented here yet. Choose another output or turn off prediction to explore this lab.";
    setErrors(found);
    if (Object.keys(found).length) { requestAnimationFrame(() => form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()); return; }
    void send({ params, workspace_id: workspaceId, request_id: newRequestId(), ...(draft.value.predict ? { prediction: { output: draft.value.output, value: Number(draft.value.guess) } } : {}) });
  };
  const cited = runs?.find((r) => r.id === runId);
  return <article className="card lab-runner">
    <h3>{lab.title}</h3><p>{lab.summary}</p>
    <details><summary>Model assumptions</summary><ul>{lab.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul></details>
    <form ref={form} onSubmit={submit} noValidate>
      <fieldset disabled={locked}><legend>Scenario settings</legend>
        {!!Object.keys(lab.presets).length && <Field label="Use a preset"><select value="" onChange={(e) => { const preset = lab.presets[e.target.value]; if (preset) update({ values: Object.fromEntries(lab.params.map((p) => [p.key, String(preset[p.key] ?? p.default)])) }); }}><option value="">Choose a preset</option>{Object.keys(lab.presets).map((p) => <option key={p} value={p}>{p.replaceAll("_", " ")}</option>)}</select></Field>}
        <div className="field-row">{lab.params.map((p) => <Field key={p.key} label={p.label} hint={`${p.unit ? `${p.unit} · ` : ""}${p.help || `Range: ${p.minimum}–${p.maximum}`}`} error={errors[p.key]}><input type="number" inputMode={p.integer ? "numeric" : "decimal"} min={p.minimum} max={p.maximum} step={p.step} value={draft.value.values[p.key] ?? ""} onChange={(e) => update({ values: { ...draft.value.values, [p.key]: e.target.value } })} /></Field>)}</div>
        {lab.predictable.length > 0 && <><label className="checkbox"><input type="checkbox" checked={draft.value.predict} onChange={(e) => update({ predict: e.target.checked })} />Predict before running</label>
          {draft.value.predict && <div className="field-row"><Field label="Predict this output"><select value={draft.value.output} onChange={(e) => update({ output: e.target.value })}>{lab.predictable.map((p) => { const meta = lab.outputs?.[p] ?? outputLabels[lab.id]?.[p]; return <option key={p} value={p}>{meta ? `${meta.label}${meta.unit ? ` (${meta.unit})` : ""}` : p.replaceAll("_", " ")}</option>; })}</select></Field><Field label="Your prediction" hint={predictionLabel ? `Prediction unit: ${predictionLabel.unit || "no unit"}. Enter your guess before running.` : "Output units aren't documented here yet."} error={errors.guess}><input type="number" step="any" value={draft.value.guess} onChange={(e) => update({ guess: e.target.value })} /></Field></div>}
        </>}
        <Button type="submit" variant="primary" busy={busy}>{draft.value.predict ? "Run with prediction" : "Run scenario"}</Button>
      </fieldset>
    </form>
    {draft.value.pending && <Notice notice={{ message: error ?? "An earlier run is unconfirmed. Checking reuses its original receipt and settings.", action: busy ? undefined : { label: "Check original run", run: () => void send(draft.value.pending!) } }} />}
    {error && !draft.value.pending && <p role="alert" className="field-error">{error}</p>}
    {draft.status === "unavailable" && <p className="muted">This browser cannot preserve run recovery after you leave. Keep this panel open until the run is confirmed.</p>}
    {result && <>{fingerprint !== inputFingerprint && <p role="status">Inputs changed since this result. Run again to compute the new settings.</p>}<LabResult run={result} label="Latest computed result" /></>}
    {historyError ? <Notice notice={{ message: "Couldn't load saved lab runs.", action: { label: "Retry lab history", run: () => void loadHistory() } }} /> : runs === null ? <Loading label="Loading saved lab runs…" /> : <>
      {runId && !cited && <p role="status">The cited run isn't available in this workspace's latest 200 lab runs.</p>}
      {cited && <LabResult run={cited} label="Cited lab result" />}
      <details><summary>Saved runs in this workspace ({runs.length})</summary><p className="muted">Showing this workspace's records from the latest 200 runs of this lab. Opening them never runs the scenario again.</p>{runs.map((r) => <p key={r.id}><Link to={labPath(workspaceId, lab.id, r.id)}>{new Date(r.created_at).toLocaleString()} · {r.prediction ? `Prediction: ${r.prediction.verdict}` : "No prediction"}</Link></p>)}</details>
    </>}
  </article>;
}
