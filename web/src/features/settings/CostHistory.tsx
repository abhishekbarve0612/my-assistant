import { useEffect, useRef, useState } from "react";
import { costDollars, getCostCsv, getCostReport, type CostReport } from "../../api/costs";
import { ApiError } from "../../api/errors";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import "./usage-history.css";

const date = (day: string) => new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`));
const number = (value: number) => value.toLocaleString("en-US");

export function CostHistory() {
  const [days, setDays] = useState(30);
  const [reload, setReload] = useState(0);
  const [report, setReport] = useState<CostReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [exportNotice, setExportNotice] = useState<NoticeState | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [status, setStatus] = useState("");
  const [dailyLimit, setDailyLimit] = useState(25);
  const [modelLimit, setModelLimit] = useState(10);
  const download = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    download.current?.abort(); download.current = null;
    setLoading(true); setNotice(null); setExportNotice(null); setStatus(""); setDownloading(false);
    void getCostReport(days, controller.signal).then((value) => {
      if (!controller.signal.aborted) { setReport(value); setDailyLimit(25); setModelLimit(10); }
    }).catch((error) => {
      if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load cost history.", action: { label: "Retry cost history", run: () => setReload((n) => n + 1) } });
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => { controller.abort(); download.current?.abort(); };
  }, [days, reload]);

  const exportCsv = async () => {
    if (download.current || !report || loading || report.days !== days || notice) return;
    const controller = new AbortController();
    download.current = controller; setDownloading(true); setExportNotice(null); setStatus("");
    let href: string | null = null;
    try {
      const blob = await getCostCsv(days, controller.signal);
      if (controller.signal.aborted) return;
      href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = href; link.download = `assistant-costs-${days}-days.csv`;
      document.body.append(link); link.click(); link.remove();
      setStatus(`CSV download started for the last ${days} days.`);
    } catch (error) {
      if (!controller.signal.aborted) setExportNotice({ message: error instanceof ApiError ? error.message : "Couldn't download the report. Try Download CSV again." });
    } finally {
      if (href) { const finishedUrl = href; setTimeout(() => URL.revokeObjectURL(finishedUrl), 0); }
      if (download.current === controller) { download.current = null; if (!controller.signal.aborted) setDownloading(false); }
    }
  };

  const unpriced = report?.lines.reduce((total, row) => total + row.unpriced_calls, 0) ?? 0;
  const calls = report?.lines.reduce((total, row) => total + row.calls, 0) ?? 0;
  const failed = report?.lines.reduce((total, row) => total + row.failed_calls, 0) ?? 0;
  const unpricedByModel = new Map<string, number>();
  for (const row of report?.lines ?? []) unpricedByModel.set(row.model, (unpricedByModel.get(row.model) ?? 0) + row.unpriced_calls);
  return <section className="cost-history" aria-labelledby="cost-history-title">
    <h3 id="cost-history-title">Cost history</h3>
    <p className="section-intro">Recorded model charges in USD. Totals can be incomplete when pricing or usage is missing. Daily rows use your saved time zone.</p>
    <div className="cost-history-toolbar">
      <Field label="Cost history period"><select value={days} onChange={(event) => setDays(Number(event.target.value))}>
        <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
      </select></Field>
      <Button variant="outline" disabled={loading || downloading} onClick={() => setReload((n) => n + 1)}>Refresh cost history</Button>
      <Button variant="outline" busy={downloading} disabled={!report || loading || !!notice || report.days !== days} onClick={() => void exportCsv()}>Download CSV</Button>
    </div>
    <Notice notice={notice} />
    <Notice notice={exportNotice} />
    <span role="status" className="save-status">{status}</span>
    {loading && <Loading label={`Loading ${days}-day cost history…`} />}
    {report && (loading || notice) && <p className="muted">{notice ? `Showing the last loaded ${report.days}-day report. The ${days}-day report could not be loaded.` : `Showing the last loaded ${report.days}-day report while refreshing.`}</p>}
    {report && <div>
      <p className="cost-history-period">Last {report.days} days</p>
      {!calls ? <p className="section-intro">No model calls recorded in the last {report.days} days.</p> : <>
        <dl className="usage-facts" aria-label="Cost history summary">
          <div><dt>Recorded cost</dt><dd>{costDollars(report.total_usd)}</dd></div>
          <div><dt>Model calls</dt><dd>{number(calls)}</dd></div>
          <div><dt>Failed calls</dt><dd>{number(failed)}</dd></div>
        </dl>
        {unpriced > 0 && <p className="callout">{number(unpriced)} {unpriced === 1 ? "call has" : "calls have"} no recorded price and {unpriced === 1 ? "is" : "are"} excluded from these amounts. A zero total does not mean those calls were free.</p>}
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Model cost table, scroll horizontally if needed">
          <table className="usage-table"><caption>Cost by model</caption>
            <thead><tr><th scope="col">Model</th><th scope="col">Calls</th><th scope="col">Recorded cost (USD)</th><th scope="col">Unpriced calls</th></tr></thead>
            <tbody>{report.by_model.slice(0, modelLimit).map((row) => <tr key={row.model}><th scope="row">{row.model}</th><td>{number(row.calls)}</td><td>{costDollars(row.cost_usd)}</td><td>{number(unpricedByModel.get(row.model) ?? 0)}</td></tr>)}</tbody>
          </table>
        </div>
        {modelLimit < report.by_model.length && <Button variant="outline" onClick={() => setModelLimit((n) => n + 10)}>Show more models</Button>}
        <details className="cost-history-details"><summary>Daily cost and token details</summary>
          <p className="section-intro">Newest day first. Failed calls may still have a charge. Missing token counts are omitted from the recorded totals.</p>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Daily usage table, scroll horizontally if needed">
            <table className="usage-table"><caption>Daily model usage</caption>
              <thead><tr>{["Day", "Model", "Tier", "Calls", "Failed", "Input tokens", "Output tokens", "Cache read", "Cache write", "Recorded cost (USD)", "Unpriced calls"].map((heading) => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
              <tbody>{report.lines.slice(0, dailyLimit).map((row) => <tr key={`${row.day}:${row.model}:${row.tier}`}>
                <th scope="row"><time dateTime={row.day}>{date(row.day)}</time></th><td>{row.model}</td><td>{row.tier}</td><td>{number(row.calls)}</td><td>{number(row.failed_calls)}</td>
                <td>{number(row.input_tokens)}</td><td>{number(row.output_tokens)}</td><td>{number(row.cache_read_tokens)}</td><td>{number(row.cache_write_tokens)}</td><td>{costDollars(row.cost_usd)}</td><td>{number(row.unpriced_calls)}</td>
              </tr>)}</tbody>
            </table>
          </div>
          <p className="muted" role="status">Showing {Math.min(dailyLimit, report.lines.length)} of {report.lines.length} daily rows.</p>
          {dailyLimit < report.lines.length && <Button variant="outline" onClick={() => setDailyLimit((n) => n + 25)}>Show more daily rows</Button>}
        </details>
      </>}
    </div>}
  </section>;
}
