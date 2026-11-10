import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { endDrill, getDrill, type DrillState } from "../../api/modes";
import { Button } from "../../ui/Button";
import "./modes.css";

/** Where the drill stands: the server holds the question, so this only reports it. */
export function DrillBar({ threadId, refreshKey }: { threadId: string; refreshKey?: unknown }) {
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
    <span><strong>Drill: {drill.subject}</strong>{active ? ` · question ${drill.position} of ${drill.total}` : drill.state === "done" ? " · finished" : " · ended"}</span>
    <span className="muted">{tally.correct} correct · {tally.partly} partly · {tally.wrong} not yet{tally.skipped ? ` · ${tally.skipped} skipped` : ""}</span>
    {active && <Button type="button" variant="outline" onClick={() => {
      setError(null);
      endDrill(threadId).then((found) => setDrill(found.drill)).catch((failure) => setError(failure instanceof ApiError ? failure.message : "Couldn't end the drill."));
    }}>End drill</Button>}
    {error && <span className="error-text" role="alert">{error}</span>}
  </div>;
}
