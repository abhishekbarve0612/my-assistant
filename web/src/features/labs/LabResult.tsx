import type { LabRun } from "../../api/labs";
const show = (v: number | boolean | null) => v === null ? "No finite result" : typeof v === "boolean" ? v ? "True" : "False" : new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 }).format(v);
export function LabResult({ run, label }: { run: LabRun; label: string }) {
  const p = run.prediction;
  return <section className="lab-result" aria-label={label}>
    <h4>{label}</h4><p className="muted">{run.title} · {new Date(run.created_at).toLocaleString()} · Computed by fixed rules</p>
    {run.demo && <p className="muted">Demo: these are recorded HashMap sample outputs, not a new calculation with the edited settings.</p>}
    {p && <p><strong>{p.verdict === "right" ? "Right, within tolerance" : p.verdict === "close" ? "Close, outside 10%" : "Off"}</strong>: you predicted {show(p.value)}; computed {show(p.actual)}. <span className="muted">{p.label}</span></p>}
    <div className="lab-table-wrap"><table><caption>Computed outputs</caption><thead><tr><th scope="col">Output</th><th scope="col">Value</th></tr></thead><tbody>{run.outputs.map((o) => <tr key={o.key}><th scope="row">{o.label}</th><td>{show(o.value)}{o.unit && ` ${o.unit}`}{o.note && <small className="muted"> · {o.note}</small>}</td></tr>)}</tbody></table></div>
    <ul>{run.verdicts.map((v, i) => <li key={i}>{v}</li>)}</ul>
    <details><summary>Settings used for this result</summary><dl className="commission-facts">{Object.entries(run.params).map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{show(value)}</dd></div>)}</dl></details>
  </section>;
}
