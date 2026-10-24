import { useCallback, useEffect, useState } from "react";
import { listDsaHabits, listDsaLog, type DsaHabit, type DsaLogEntry } from "../../api/dsa";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { Link, navigate, paths, useSearch } from "../../router";

export const VERDICT = { accepted: "Accepted", wrong_answer: "Wrong answer", time_limit: "Time limit", runtime_error: "Runtime error", not_submitted: "Not submitted" };

export function DsaLog() {
  const [items, setItems] = useState<DsaLogEntry[] | null>(null);
  const [habits, setHabits] = useState<DsaHabit[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const search = useSearch(); const params = new URLSearchParams(search);
  const difficulty = params.get("difficulty") ?? ""; const tag = params.get("topic") ?? "";
  const requested = Number(params.get("shown") ?? 10); const visible = Number.isInteger(requested) ? Math.max(10, Math.min(200, requested)) : 10;
  const filter = (changes: Record<string, string>) => {
    const next = new URLSearchParams(window.location.search);
    for (const [key, value] of Object.entries(changes)) { if (value) next.set(key, value); else next.delete(key); }
    navigate(`${window.location.pathname}${next.size ? `?${next}` : ""}`);
  };
  const retry = useCallback(() => setRefresh((n) => n + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    listDsaLog(controller.signal).then((rows) => { if (!controller.signal.aborted) { setItems(rows); setError(null); } }, () => { if (!controller.signal.aborted) setError("Couldn't refresh practice history. Any results below are from the last load."); });
    listDsaHabits(controller.signal).then((rows) => { if (!controller.signal.aborted) setHabits(rows); }, () => {});
    return () => controller.abort();
  }, [refresh]);
  // Active attempts never contribute topic names, counts, or filters that give away a pattern.
  const tags = [...new Set((items ?? []).filter((s) => s.state === "ended").flatMap((s) => s.tags))].sort();
  const shown = (items ?? []).filter((s) => (!difficulty || s.difficulty === difficulty) && (!tag || s.state === "ended" && s.tags.includes(tag)));
  return <section className="dsa-log today-section" aria-labelledby="dsa-log-heading">
    <div className="dsa-heading-row"><h2 id="dsa-log-heading">Practice history</h2><Button onClick={retry}>Refresh history</Button></div>
    {error && <Notice notice={{ message: error, action: { label: "Retry history", run: retry } }} />}
    {!items && !error && <Loading label="Loading practice history…" />}
    {items?.length === 0 && <p className="muted">No practice sessions yet. Open a problem above to begin.</p>}
    {!!items?.length && <>
      <div className="dsa-filter-row"><Field label="Difficulty"><select value={difficulty} onChange={(e) => filter({ difficulty: e.target.value, shown: "" })}><option value="">All difficulties</option>{["Easy", "Medium", "Hard"].map((d) => <option key={d}>{d}</option>)}</select></Field>
      <Field label="Completed-session topic"><select value={tag} onChange={(e) => filter({ topic: e.target.value, shown: "" })}><option value="">All topics</option>{tags.map((t) => <option key={t}>{t}</option>)}</select></Field></div>
      {(difficulty || tag) && <Button onClick={() => filter({ difficulty: "", topic: "", shown: "" })}>Clear history filters</Button>}
      <p className="muted">Showing {Math.min(visible, shown.length)} of {shown.length} matches in the latest {items.length} sessions (up to 200). Filters apply to this window.</p>
      {!shown.length && <p>No sessions match these filters.</p>}
      <ul className="dsa-history">{shown.slice(0, visible).map((s) => <li key={s.session_id}><Link to={paths.dsaThread(s.thread_id)} className="dsa-history-link">
        <strong>{s.label}</strong><span>{s.mode === "tutor" ? "Tutor" : s.style === "real" ? "Real interview" : "Live interview"}{s.pen_paper ? " · Pen and paper" : ""} · {s.state === "active" ? "In progress" : "Ended"}</span>
        {s.state === "ended" && <small>{s.verdict ? `Self-reported: ${VERDICT[s.verdict]}` : "No verdict reported"}{s.minutes !== null ? ` · ${s.minutes} min` : ""}{s.flags > 0 ? ` · ${s.flags} flags recorded` : ""}</small>}
      </Link></li>)}</ul>
      {visible < shown.length && <Button variant="outline" onClick={() => filter({ shown: String(visible + 10) })}>Load more sessions</Button>}
    </>}
    {!!habits.length && !items?.some((s) => s.state === "active" && s.style === "real") && <section><h3>Patterns in your practice</h3><ul>{habits.map((h) => <li key={h.key}>{h.text}: {h.count} of {h.of} sessions.</li>)}</ul></section>}
  </section>;
}
