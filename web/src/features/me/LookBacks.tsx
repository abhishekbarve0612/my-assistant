import { useCallback, useEffect, useId, useState } from "react";
import { ApiError, createLookBack, getLookBackEvery, listLookBacks, setLookBackEvery } from "../../api/client";
import type { LookBack, LookBackFigure } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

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
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { const [chosen, found] = await Promise.all([getLookBackEvery(), listLookBacks()]); setEvery(chosen); setItems(found); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load your look-backs."); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const choose = async (days: 0 | 7 | 14 | 30) => {
    const previous = every;
    setEvery(days);
    try { await setLookBackEvery(days); } catch { setEvery(previous); setError("Couldn't save that. Try again."); }
  };
  const now = async () => {
    setBusy(true); setError(null);
    try { const made = await createLookBack(); setItems((current) => [made, ...current]); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't make a look-back."); }
    finally { setBusy(false); }
  };

  return <section className="settings-section" aria-labelledby={headingId}>
    <h2 id={headingId}>Look back</h2>
    <p className="section-intro">A longer look back than the weekly check-in. Each number opens to the records behind it.</p>
    {error && <Notice notice={{ message: error }} />}
    {every !== null && <fieldset className="segmented">
      <legend className="sr-only">How often</legend>
      {EVERY.map((option) => <label key={option.days} className={option.days === every ? "is-selected" : ""}>
        <input type="radio" name="lookback-every" checked={option.days === every} onChange={() => void choose(option.days)} />
        <span>{option.label}</span>
      </label>)}
    </fieldset>}
    <div className="card-actions"><Button type="button" variant="outline" busy={busy} onClick={() => void now()}>Look back now</Button></div>
    {items.map((item) => <article key={item.id} className="card lookback" aria-label={`Look back ${item.period_start} to ${item.period_end}`}>
      <p className="eyebrow">{item.period_start} to {item.period_end}</p>
      {item.figures.every((f) => !f.value) ? <p className="muted">Nothing recorded in this period.</p>
        : <ul className="plain-list">{item.figures.filter((f) => f.value).map((figure) => <Figure key={figure.key} figure={figure} />)}</ul>}
    </article>)}
  </section>;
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
