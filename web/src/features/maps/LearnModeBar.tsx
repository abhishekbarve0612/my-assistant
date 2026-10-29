import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { endLearn, getMapNode, threadLearn, type LearnSession } from "../../api/maps";
import { Button } from "../../ui/Button";
import "./maps.css";

const STEP_LABELS = { warm_up: "Warm-up", explain: "Explain", check: "Check", wrap: "Wrap-up", done: "Finished" } as const;
const ORDER = ["warm_up", "explain", "check", "wrap"] as const;

/** Shows Learn mode's step in a study or tutor thread, with a switch back to Answer mode. */
export function LearnModeBar({ threadId, refreshKey }: { threadId: string; refreshKey?: unknown }) {
  const [session, setSession] = useState<LearnSession | null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    threadLearn(threadId).then(async (found) => {
      if (!live) return;
      setSession(found);
      if (found) { const node = await getMapNode(found.node_id).catch(() => null); if (live) setTitle(node?.title ?? ""); }
    }).catch(() => { if (live) setSession(null); });
    return () => { live = false; };
  }, [threadId, refreshKey]);
  if (!session) return null;
  const off = async () => {
    try { await endLearn(threadId); setSession(null); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't switch modes."); }
  };
  return <div className="learn-bar" role="status" aria-label="Learn mode">
    <span><strong>Learn mode</strong>{title ? `: ${title}` : ""}</span>
    <ol className="learn-steps">{ORDER.map((step) => {
      const at = session.step === "done" ? ORDER.length : ORDER.indexOf(session.step as (typeof ORDER)[number]);
      const index = ORDER.indexOf(step);
      return <li key={step} className={index < at ? "done" : index === at ? "current" : ""} aria-current={index === at ? "step" : undefined}>{STEP_LABELS[step]}</li>;
    })}</ol>
    {session.step === "done" && <span className="muted">{STEP_LABELS.done}</span>}
    <Button variant="outline" onClick={() => void off()}>Switch to Answer mode</Button>
    {error && <span className="error-text">{error}</span>}
  </div>;
}
