import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { endDrill, getDrill, type DrillState } from "../../api/modes";
import { CompanionFace } from "../../ui/CompanionFace";
import { useAppearance } from "../../theme/appearance";
import { Button } from "../../ui/Button";
import "./modes.css";

/** Where the drill stands: the server holds the question, so this only reports it. */
export function DrillBar({ threadId, refreshKey }: { threadId: string; refreshKey?: unknown }) {
  const { style } = useAppearance();
  const [drill, setDrill] = useState<DrillState | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getDrill(threadId).then((found) => { if (live) setDrill(found.drill); }).catch(() => { if (live) setDrill(null); });
    return () => { live = false; };
  }, [threadId, refreshKey]);
  if (!drill) return <p className="muted drill-hint">Say what to drill and how many questions, for example “Spring Core, 8 questions”.</p>;
  const { tally } = drill;
  const active = drill.state === "active";
  return <div className="drill-bar" role="status" aria-label="Drill progress">
    {style === "companion" && drill.state === "done" && <CompanionFace size={40} mood="happy" />}
    <svg className="drill-ring" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true"><circle cx="20" cy="20" r="16" fill="none" stroke="var(--room-study)" strokeWidth="4" /><circle cx="20" cy="20" r="16" fill="none" stroke="var(--room-study-strong)" strokeWidth="4" pathLength="100" strokeDasharray={`${drill.total > 0 ? Math.max(0, Math.min(100, (drill.state === "done" ? drill.total : drill.position - 1) / drill.total * 100)) : 0} 100`} transform="rotate(-90 20 20)" strokeLinecap="round" /></svg>
    <span><strong>Drill: {drill.subject}</strong>{active ? ` · question ${drill.position} of ${drill.total}` : drill.state === "done" ? " · finished" : " · ended"}</span>
    <span className="muted">{tally.correct} correct · {tally.partly} partly · {tally.wrong} not yet{tally.skipped ? ` · ${tally.skipped} skipped` : ""}</span>
    {active && <Button type="button" variant="outline" onClick={() => {
      setError(null);
      endDrill(threadId).then((found) => setDrill(found.drill)).catch((failure) => setError(failure instanceof ApiError ? failure.message : "Couldn't end the drill."));
    }}>End drill</Button>}
    {error && <span className="error-text" role="alert">{error}</span>}
  </div>;
}
