import { useCallback, useEffect, useState } from "react";
import { ApiError, getUsageTraces } from "../../api/client";
import type { TraceKind, UsageTraces as Traces } from "../../api/contracts";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import "./usage-history.css";

const LABELS: Record<string, string> = {
  tutor: "Tutor", coach: "Coach", mentor: "Mentor", interviewer: "Interviewer", thinking_partner: "Thinking partner",
};

const label = (name: string) => LABELS[name] ?? name.replace(/_/g, " ");
const percent = (share: number) => `${Math.round(share * 100)}%`;
const usd = (micro: number | null) => micro === null ? "Not reported" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 4, maximumFractionDigits: 6 }).format(micro / 1_000_000);
const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`;

/** Where tokens go: cost per turn, cache reuse, and a row per role or background job (V4 H1). */
export function UsageTraces() {
  const [traces, setTraces] = useState<Traces | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);

  const load = useCallback(async () => {
    setNotice(null);
    try { setTraces(await getUsageTraces(7)); } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load usage details.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  if (notice) return <Notice notice={notice} />;
  if (!traces) return <Loading />;
  if (!traces.overall) return <p className="section-intro">No model calls in the last {traces.days} days.</p>;
  const turns = traces.turns;
  return <div className="usage-traces">
    <h3>Where tokens go, last {traces.days} days</h3>
    {traces.estimated && <p className="callout">Some figures are estimates from the size of what was sent (about four bytes a token), because no provider reported them.</p>}
    {turns && <dl className="usage-facts" aria-label="Per turn">
      <div><dt>Turns</dt><dd>{turns.count}</dd></div>
      <div><dt>Steps per turn</dt><dd>{turns.mean_rounds}</dd></div>
      <div><dt>Prompt tokens per turn</dt><dd>{turns.mean_prompt_tokens.toLocaleString()}</dd></div>
      <div><dt>Read from cache</dt><dd>{percent(traces.overall.cache_read_share)}</dd></div>
      <div><dt>Cost per turn</dt><dd>{usd(turns.mean_charged_microusd)}</dd></div>
      <div><dt>Typical turn time</dt><dd>{seconds(turns.median_ms)}</dd></div>
    </dl>}
    <div className="table-scroll"><table className="usage-table">
      <caption>By role or background job</caption>
      <thead><tr><th scope="col">What</th><th scope="col">Calls</th><th scope="col">Prompt tokens per call</th><th scope="col">From cache</th><th scope="col">Typical time</th><th scope="col">Cost</th></tr></thead>
      <tbody>{traces.by_kind.map((row: TraceKind) => <tr key={row.name}>
        <th scope="row">{label(row.name)}</th>
        <td>{row.calls}</td>
        <td>{row.mean_prompt_tokens.toLocaleString()}</td>
        <td>{percent(row.cache_read_share)}</td>
        <td>{seconds(row.median_ms)}</td>
        <td>{usd(row.charged_microusd)}</td>
      </tr>)}</tbody>
    </table></div>
    <p className="section-intro">Models: {Object.entries(traces.models).map(([tier, model]) => `${tier} ${model}`).join(" · ")}. Change your chat model in <a href="#settings-models">Models</a>. Background and light model assignments are managed on the server.</p>
  </div>;
}
