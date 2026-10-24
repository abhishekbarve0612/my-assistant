import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { dismissDsaRevisit, listDsaRevisits, type DsaRevisitData } from "../../api/dsa";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

/** Optional Today content; its failure never hides the rest of the day's work. */
export function DsaRevisit() {
  const [item, setItem] = useState<DsaRevisitData | null>(null); const [error, setError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0); const [busy, setBusy] = useState(false);
  const lock = useRef(false); const generation = useRef(0); const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController(); const token = ++generation.current;
    listDsaRevisits(controller.signal).then((rows) => { if (!controller.signal.aborted && token === generation.current) { setItem(rows[0] ?? null); setError(null); } }, (e) => {
      if (!controller.signal.aborted && !(e instanceof ApiError && e.code === "route_missing")) setError("Couldn't check re-solves. The rest of Today is available.");
    });
    return () => { mounted.current = false; controller.abort(); };
  }, [refresh]);
  const dismiss = async () => {
    if (!item || lock.current) return;
    const id = item.id; lock.current = true; setBusy(true); setError(null); ++generation.current;
    try { await dismissDsaRevisit(id); if (mounted.current) setItem((current) => current?.id === id ? null : current); }
    catch {
      try {
        const found = await listDsaRevisits();
        if (mounted.current) { setItem(found[0] ?? null); setError(found.some((r) => r.id === id) ? "The re-solve is still listed. Retry dismissal deliberately if you want to remove it." : null); }
      } catch { if (mounted.current) setError("Couldn't confirm dismissal. Refresh re-solves before trying again."); }
    } finally { lock.current = false; if (mounted.current) setBusy(false); }
  };
  if (!item && !error) return null;
  return <section className="today-section" aria-label="DSA re-solve"><h2>Solve again</h2>
    {error && <Notice notice={{ message: error, action: { label: "Refresh re-solves", run: () => setRefresh((n) => n + 1) } }} />}
    {item && <article className="card"><h3>{item.label}</h3><p>{item.text}</p><p className="muted">Due {item.due_on}{item.difficulty ? ` · ${item.difficulty}` : ""}</p><div className="form-actions"><Link className="button button-primary" to={paths.dsaSetup(item.workspace_id, item.problem_id)}>Practise again</Link><Button busy={busy} disabled={busy || !!error && error.includes("before trying again")} onClick={() => void dismiss()}>Dismiss re-solve</Button></div></article>}
  </section>;
}
