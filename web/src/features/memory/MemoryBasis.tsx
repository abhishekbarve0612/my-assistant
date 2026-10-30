import { useEffect, useState } from "react";
import { explainMemory, type MemoryExplanation } from "../../api/personalCoaching";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

export const BASIS_LABELS = { owner_statement: "You stated this", observed_attempts: "Based on recorded attempts", assistant_hypothesis: "Assistant interpretation · awaiting your judgment", legacy_unknown: "Earlier memory · origin wasn't recorded" };
export function MemoryBasis({ id }: { id: string }) {
  const [open, setOpen] = useState(false); const [data, setData] = useState<MemoryExplanation | null>(null); const [error, setError] = useState(false);
  useEffect(() => { if (!open) return; const abort = new AbortController(); setError(false); void explainMemory(id, abort.signal).then(result => { if (!abort.signal.aborted) setData(result); }).catch(() => { if (!abort.signal.aborted) setError(true); }); return () => abort.abort(); }, [id, open]);
  return <div><Button aria-expanded={open} onClick={() => setOpen(v => !v)}>Why is this remembered?</Button>{open && <div>{error && <Notice notice={{ message: "The supporting details aren't available. You can still correct or forget this memory." }} />}{data && <><p>{BASIS_LABELS[data.basis] ?? BASIS_LABELS.legacy_unknown}</p><p className="muted">{data.freshness === "review_due" ? "Ready for your review" : data.freshness.replaceAll("_", " ")}</p>{data.last_confirmed_at && <p className="muted">Last confirmed: {new Date(data.last_confirmed_at).toLocaleDateString()}</p>}{data.supporting_refs.length ? <ul>{data.supporting_refs.map(ref => <li key={`${ref.kind}:${ref.id}`}>{ref.kind.replaceAll("_", " ")} · {ref.id}</li>)}</ul> : <p className="muted">No accessible supporting references were recorded.</p>}</>}</div>}</div>;
}
