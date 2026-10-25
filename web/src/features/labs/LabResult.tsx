import { useState } from "react";
import { Button } from "../../ui/Button";
import type { LabRun } from "../../api/labs";
const show = (v: number | boolean | null) => v === null ? "No finite result" : typeof v === "boolean" ? v ? "True" : "False" : new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 }).format(v);
export function LabResult({ run, label }: { run: LabRun; label: string }) {
  const p = run.prediction;
  const [copy, setCopy] = useState<"copied" | "manual" | null>(null);
  const comparisons: Record<string, string[]> = {
    "cache-eviction": ["lru_hits", "lfu_hits", "fifo_hits"],
    "consistent-hashing": ["keys_moved", "ideal_moved", "modulo_moved"],
    cache: ["db_utilization", "db_utilization_cold"],
    "token-bucket": ["accepted", "rejected"],
  };
  const bars = (comparisons[run.lab_id] ?? []).map((key) => run.outputs.find((o) => o.key === key));
  const comparable = bars.length > 1 && bars.every((o) => o && typeof o.value === "number" && Number.isFinite(o.value) && o.value >= 0 && o.unit === bars[0]?.unit);
  const maximum = Math.max(1, ...bars.map((o) => typeof o?.value === "number" ? o.value : 0));
  return <section className="lab-result" aria-label={label}>
    <h4>{label}</h4><p className="muted">{run.title} · {new Date(run.created_at).toLocaleString()} · Computed by fixed rules</p>
    {run.demo && <p className="muted">Demo: these are recorded HashMap sample outputs, not a new calculation with the edited settings.</p>}
    {p && <p><strong>{p.verdict === "right" ? "Right, within tolerance" : p.verdict === "close" ? "Close, outside 10%" : "Off"}</strong>: you predicted {show(p.value)}; computed {show(p.actual)}. <span className="muted">{p.label}</span></p>}
    <div className="lab-table-wrap"><table><caption>Computed outputs</caption><thead><tr><th scope="col">Output</th><th scope="col">Value</th></tr></thead><tbody>{run.outputs.map((o) => <tr key={o.key}><th scope="row">{o.label}</th><td>{show(o.value)}{o.unit && ` ${o.unit}`}{o.note && <small className="muted"> · {o.note}</small>}</td></tr>)}</tbody></table></div>
    {comparable && <figure className="lab-comparison"><figcaption>Computed comparison · {bars[0]?.unit || "requests"}</figcaption>{bars.map((o) => o && <div key={o.key}><label>{o.label}: {show(o.value)} {o.unit}<meter min={0} max={maximum} value={Number(o.value)}>{show(o.value)} {o.unit}</meter></label></div>)}</figure>}
    {run.table !== null && <div><Button onClick={async () => { try { if (!navigator.clipboard?.writeText) throw new Error(); await navigator.clipboard.writeText(run.table!); setCopy("copied"); } catch { setCopy("manual"); } }}>Copy static result</Button>{copy && <p role="status">{copy === "copied" ? "Static result copied." : "Clipboard unavailable. Select and copy the static result below."}</p>}{copy === "manual" && <label>Static result for manual copying<textarea readOnly value={run.table} onFocus={(e) => e.currentTarget.select()} /></label>}</div>}
    <ul>{run.verdicts.map((v, i) => <li key={i}>{v}</li>)}</ul>
    <details><summary>Settings used for this result</summary><dl className="commission-facts">{Object.entries(run.params).map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{show(value)}</dd></div>)}</dl></details>
  </section>;
}
