import { useState } from "react";
import { ApiError, recallFrom } from "../../api/client";
import { Button } from "../../ui/Button";

/** "Make recall questions" for one note or source: 3-5 questions, proposed on Practice for an OK. */
export function MakeRecall({ workspaceId, kind, id, name }: { workspaceId: string; kind: "note" | "source"; id: string; name: string }) {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const make = async () => {
    setBusy(true); setStatus("");
    try {
      await recallFrom(workspaceId, kind, id);
      setStatus("Writing questions. They'll wait on Practice for your OK.");
    } catch (failure) { setStatus(failure instanceof ApiError ? failure.message : "Couldn't ask for recall questions."); }
    finally { setBusy(false); }
  };
  return <span className="make-recall">
    <Button type="button" variant="ghost" busy={busy} disabled={busy || !!status} onClick={() => void make()} aria-label={`Make recall questions from ${name}`}>Recall questions</Button>
    <span className="muted" role="status">{status}</span>
  </span>;
}
