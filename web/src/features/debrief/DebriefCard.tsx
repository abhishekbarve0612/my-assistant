import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { debriefFeedback, dismissDebrief, getDebrief, getDebriefSettings, type Debrief, type DebriefFeedbackKind, type DebriefTask, type EvidenceRef } from "../../api/debrief";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { DebriefEvidence } from "./DebriefEvidence";
import { DebriefTaskDestination } from "./DebriefTaskDestination";
import "./debrief.css";

interface Pending { kind: DebriefFeedbackKind | "dismiss"; target?: string }
const isPending = (v: unknown): v is Pending | null => v === null || !!v && typeof v === "object" && "kind" in v && ["not_right", "not_now", "too_much", "too_soft", "too_harsh", "dismiss"].includes(String(v.kind)) && (!("target" in v) || typeof v.target === "string");
const applied = (d: Debrief, p: Pending) => p.kind === "dismiss" ? d.state === "dismissed"
  : p.kind === "not_now" ? d.tasks.some((t) => t.key === p.target && t.state === "not_now")
  : p.kind === "not_right" ? !d.went_well.some((s) => s.id === p.target) && !d.noticed.some((s) => s.key === p.target) && d.better?.key !== p.target : false;

export function DebriefCard({ record, onChange, historical = false }: { record: Debrief; onChange: (d: Debrief) => void; historical?: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const [line, setLine] = useState<{ target: string; text: string; refs: EvidenceRef[] } | null>(null);
  const [busy, setBusy] = useState(false); const writer = useRef<AbortController | null>(null);
  const [error, setError] = useState<string | null>(null); const [status, setStatus] = useState("");
  const pending = useStoredDraft<Pending | null>(`debrief:feedback:${record.id}`, null, isPending);
  const locked = busy || !!pending.value;
  useEffect(() => () => writer.current?.abort(), []);

  const check = async () => {
    if (writer.current) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true);
    try {
      const [d, settings] = await Promise.all([getDebrief(record.id, controller.signal), getDebriefSettings(controller.signal)]);
      if (controller.signal.aborted) return;
      onChange(d); pending.clear(); setError(null); setLine(null);
      setStatus(`Saved record checked; nothing was resent. Debrief tone: ${settings.tone}; at most ${settings.max_tasks} tasks.`);
    } catch (e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Couldn't check the saved debrief."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const change = async (kind: Pending["kind"], target?: string) => {
    if (writer.current || pending.value) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus("");
    const intent = { kind, ...(target ? { target } : {}) }; pending.setValue(intent);
    try {
      const d = kind === "dismiss" ? await dismissDebrief(record.id, controller.signal) : await debriefFeedback(record.id, kind, target, controller.signal);
      if (controller.signal.aborted) return;
      onChange(d); pending.clear(); setLine(null);
      if (["too_much", "too_soft", "too_harsh"].includes(kind)) {
        try {
          const settings = await getDebriefSettings(controller.signal);
          if (!controller.signal.aborted) setStatus(`Got it: ${settings.tone} tone and at most ${settings.max_tasks} tasks from tomorrow.`);
        } catch { if (!controller.signal.aborted) setStatus("Feedback saved. Check Daily debrief settings to see the current choices."); }
      } else setStatus(kind === "not_right" ? "Line removed. Its records will stop counting in future debriefs." : kind === "not_now" ? "Set aside. Accepted work keeps its place." : "Debrief dismissed.");
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) { pending.clear(); setError(e.message); }
      else {
        try {
          const saved = await getDebrief(record.id, controller.signal);
          if (controller.signal.aborted) return;
          onChange(saved);
          if (applied(saved, intent)) { pending.clear(); setLine(null); setStatus("The saved debrief confirms the change."); }
          else setError("Couldn't confirm that change. Check the saved record and preferences before another change.");
        } catch { if (!controller.signal.aborted) setError("Couldn't confirm that change. Check the saved record and preferences before another change."); }
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const inspect = (target: string, text: string, refs: EvidenceRef[]) => setLine({ target, text, refs });
  const hidden = !historical && ["dismissed", "skipped"].includes(record.state);
  if (hidden) return status ? <p role="status" className="save-status">{status}</p> : null;
  const planned = record.tasks.filter((t) => t.state === "planned");
  return <article className="card debrief-card" aria-label="Daily debrief">
    <header>
      <p className="eyebrow">{record.covers_date} · {record.counts.items ?? 0} sessions · {record.counts.records ?? 0} records{historical && record.state === "dismissed" ? " · Dismissed" : ""}</p>
      <h2>{record.origin === "owner" ? "Today so far" : "Yesterday, looked over"}</h2>
      {record.note && <p>{record.note}</p>}
    </header>
    {record.went_well.length > 0 && <section aria-label="Went well"><h3>Went well</h3><ul className={`plain-list debrief-lines ${expanded ? "is-expanded" : ""}`}>
      {record.went_well.map((s) => <li key={s.id} className="debrief-line mark-good"><span className="debrief-kind">✓ Strength</span><button type="button" className="debrief-evidence-button" onClick={() => inspect(s.id, s.text, [s.ref])}>{s.text}</button></li>)}
    </ul></section>}
    {record.noticed.length > 0 && <section aria-label="What I noticed"><h3>What I noticed</h3><ul className={`plain-list debrief-lines ${expanded ? "is-expanded" : ""}`}>
      {record.noticed.map((n) => <li key={n.key} className={`debrief-line ${n.kind === "repeat" ? "mark-mistake" : "mark-missed"}`}><span className="debrief-kind">{n.kind === "repeat" ? "↻ Repeat" : n.kind === "weak" ? "△ Weak topic" : "△ Slipping"}</span><button type="button" className="debrief-evidence-button" onClick={() => inspect(n.key, n.text, n.refs)}>{n.text}</button></li>)}
    </ul></section>}
    {!record.went_well.length && !record.noticed.length && <p className="muted">No further findings in these records.</p>}
    {(record.went_well.length > 1 || record.noticed.length > 1) && <Button className="debrief-show-all" aria-expanded={expanded} onClick={() => setExpanded((v) => !v)}>{expanded ? "Show less" : "Show all"}</Button>}
    {record.better && <section className="debrief-line mark-clarity" aria-label="Getting better"><h3>Getting better</h3><button type="button" className="debrief-evidence-button" onClick={() => inspect(record.better!.key, record.better!.text, record.better!.refs)}>{record.better.text}</button></section>}
    {!!planned.length && <p className="muted">{planned.length} focus suggestion{planned.length === 1 ? " is" : "s are"} in your day plan. Accept, shrink, or set them aside there.</p>}
    {record.tasks.filter((t) => t.state !== "planned").map((t) => <Task key={t.key} task={t} locked={locked} historical={historical} onNotNow={() => void change("not_now", t.key)} />)}
    {record.wording === "template" && <p className="muted debrief-provenance">From recorded feedback · Template wording{record.reason ? ` · ${record.reason}` : ""}</p>}
    {record.wording === "model" && <p className="muted debrief-provenance">From recorded feedback · Model wording</p>}
    {!historical && <footer className="card-actions debrief-footer">
      <Button disabled={locked} onClick={() => void change("too_much")}>Too much</Button>
      <Button disabled={locked} onClick={() => void change("too_soft")}>Too soft</Button>
      <Button disabled={locked} onClick={() => void change("too_harsh")}>Too harsh</Button>
      <Button disabled={locked} onClick={() => void change("dismiss")}>Dismiss debrief</Button>
    </footer>}
    {pending.value && !busy && <Notice notice={{ message: error ?? "A previous change needs checking before another write.", action: { label: "Check saved debrief", run: () => void check() } }} />}
    {error && !pending.value && <p role="alert" className="field-error">{error}</p>}
    {pending.status === "unavailable" && <p className="muted">This browser cannot keep recovery information when you leave this page.</p>}
    <p className="save-status" role="status">{status}</p>
    {line && <DebriefEvidence refs={line.refs} text={line.text} onClose={() => setLine(null)} correction={{ busy: locked, inFlight: busy, correct: () => void change("not_right", line.target) }} />}
  </article>;
}

function Task({ task: t, locked, historical, onNotNow }: { task: DebriefTask; locked: boolean; historical: boolean; onNotNow: () => void }) {
  return <section className={`debrief-task ${t.state === "not_now" ? "is-aside" : ""}`} aria-label={t.title}>
    <p className="eyebrow">{t.state === "not_now" ? "Set aside" : t.main ? "Today's focus · Not on your plan" : "Small task · Not on your plan"}</p>
    <h3>{t.title}</h3><p><strong>Why:</strong> {t.reason}</p>
    <dl className="commission-facts"><div><dt>Effort</dt><dd>{t.minutes} min</dd></div><div><dt>Done when</dt><dd>{t.finish_condition}</dd></div>
      {t.smaller_version && <div><dt>Smaller version</dt><dd>{t.smaller_version}{t.smaller_minutes != null ? ` (${t.smaller_minutes} min)` : ""}</dd></div>}
    </dl>
    {t.state !== "not_now" && !historical && <div className="card-actions"><DebriefTaskDestination task={t} /><Button disabled={locked} onClick={onNotNow}>Not now</Button></div>}
  </section>;
}
