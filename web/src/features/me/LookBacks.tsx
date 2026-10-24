import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ApiError, createLookBack, getLookBackEvery, listLookBacks, setLookBackEvery } from "../../api/client";
import type { LookBack, LookBackFigure } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { DeferredPanel } from "../../ui/DeferredPanel";
const loadDebriefHistory = () => import("../debrief/DebriefHistory");

const EVERY: { days: 0 | 7 | 14 | 30; label: string }[] = [
  { days: 7, label: "Every week" }, { days: 14, label: "Every two weeks" }, { days: 30, label: "Every month" }, { days: 0, label: "Never" },
];

/**
 * Looking back over a longer stretch: what got fixed, recall, interview scores next to the
 * period before, and plans that changed. Every number opens to the records it counts.
 */
export function LookBacks() {
  const headingId = useId();
  const [every, setEvery] = useState<number | null>(null);
  const [items, setItems] = useState<LookBack[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [loading, setLoading] = useState(true);
  const [uncertain, setUncertain] = useState(false);
  const [status, setStatus] = useState("");
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const locked = busy || loading || uncertain;

  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setLoading(true); setNotice(null); setStatus("");
    try {
      const [chosen, found] = await Promise.all([getLookBackEvery(controller.signal), listLookBacks(controller.signal)]);
      if (!controller.signal.aborted) { setEvery(chosen); setItems(found); setUncertain(false); }
    }
    catch (failure) { if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load your look-backs.", action: { label: "Retry look-backs", run: () => void load() } }); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);

  const choose = async (days: 0 | 7 | 14 | 30) => {
    if (writer.current || locked) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setNotice(null); setStatus("");
    try { const saved = await setLookBackEvery(days, controller.signal); if (!controller.signal.aborted) { setEvery(saved); setStatus("Look-back frequency saved."); } }
    catch (failure) {
      if (!controller.signal.aborted) {
        const ambiguous = !(failure instanceof ApiError) || failure.code === "offline" || failure.status >= 500;
        setUncertain(ambiguous);
        setNotice({ message: ambiguous ? "Couldn't confirm that frequency was saved. Recheck saved look-backs before another change." : failure.message, action: { label: "Retry look-backs", run: () => void load() } });
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const now = async () => {
    if (writer.current || locked || every === null) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setNotice(null); setStatus("");
    try { const made = await createLookBack(undefined, controller.signal); if (!controller.signal.aborted) { setItems((current) => [made, ...current.filter((item) => item.id !== made.id)]); setStatus("Look-back ready."); } }
    catch (failure) {
      if (!controller.signal.aborted) {
        setUncertain(!(failure instanceof ApiError) || failure.code === "offline" || failure.status >= 500);
        setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't confirm the look-back was created. Reload before creating another.", action: { label: "Retry look-backs", run: () => void load() } });
      }
    }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <><section className="settings-section" aria-labelledby={headingId}>
    <h2 id={headingId}>Look back</h2>
    <p className="section-intro">A longer look back than the weekly check-in. Each number opens to the records behind it.</p>
    <Notice notice={notice} />
    {loading && <Loading label="Loading look-backs…" />}
    {every !== null && <fieldset className="segmented" disabled={locked}>
      <legend className="sr-only">How often</legend>
      {EVERY.map((option) => <label key={option.days} className={option.days === every ? "is-selected" : ""}>
        <input type="radio" name="lookback-every" checked={option.days === every} onChange={() => void choose(option.days)} />
        <span>{option.label}</span>
      </label>)}
    </fieldset>}
    <div className="card-actions"><Button type="button" variant="outline" busy={busy} disabled={loading || uncertain || every === null} onClick={() => void now()}>Look back now</Button><span className="save-status" role="status">{status}</span></div>
    {items.map((item) => <article key={item.id} className="card lookback" aria-label={`Look back ${item.period_start} to ${item.period_end}`}>
      <p className="eyebrow">{item.period_start} to {item.period_end}</p>
      {item.figures.every((f) => !f.value) ? <p className="muted">Nothing recorded in this period.</p>
        : <ul className="plain-list">{item.figures.filter((f) => f.value).map((figure) => <Figure key={figure.key} figure={figure} />)}</ul>}
    </article>)}
  </section><div id="daily-debrief-history" className="anchor-section" tabIndex={-1}><DeferredPanel name="debrief history" load={loadDebriefHistory}>{({ DebriefHistory }) => <DebriefHistory />}</DeferredPanel></div></>;
}

function Figure({ figure }: { figure: LookBackFigure }) {
  const average = figure.key.startsWith("interview_");
  return <li>
    <details>
      <summary><strong>{figure.value}</strong> {figure.label}
        {average && figure.previous != null && <span className="muted"> (before: {figure.previous})</span>}
        {!!figure.disputed && <span className="muted"> · {figure.disputed} disputed, left out</span>}
      </summary>
      {figure.evidence && <p className="muted">{figure.evidence}</p>}
      <ul className="plain-list lookback-records">{figure.records.map((r) => <li key={`${r.kind}:${r.id}`}>{r.label}</li>)}</ul>
    </details>
  </li>;
}
