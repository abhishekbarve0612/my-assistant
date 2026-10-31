import { useEffect, useRef, useState } from "react";
import { newRequestId } from "../../api/client";
import { companionCapabilities, decideOverlay, getOverlays, getSkim, revealSkim, type Answer, type Overlay, type OverlayList, type Skim } from "../../api/learningActivities";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import "../learning/learning-companion.css";

export function NoteLearningPanel({ noteId, revisionId }: { noteId: string; revisionId: string }) {
  const [data, setData] = useState<OverlayList | null>(null); const [skim, setSkim] = useState<Skim | null>(null);
  const [answer, setAnswer] = useState<Answer | null>(null); const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [enabled, setEnabled] = useState(false); const live = useRef(true); const requests = useRef(new Map<string, string>());
  const requestId = (key: string) => { if (!requests.current.has(key)) requests.current.set(key, newRequestId()); return requests.current.get(key)!; };
  useEffect(() => {
    live.current = true; const abort = new AbortController(); setData(null); setSkim(null); setAnswer(null); setEnabled(false); setError(null);
    void companionCapabilities(abort.signal).then(async caps => { if (!caps.learning || abort.signal.aborted) return; setEnabled(true); const [marks, content] = await Promise.all([getOverlays(noteId, revisionId, abort.signal), getSkim(noteId, revisionId, abort.signal)]); if (!abort.signal.aborted) { setData(marks); setSkim(content); } }).catch(() => { if (!abort.signal.aborted) setError("Learning marks are unavailable for this exact version."); });
    return () => { live.current = false; abort.abort(); };
  }, [noteId, revisionId]);
  const decide = async (overlay: Overlay, decision: "accept" | "dismiss") => { setBusy(true); setError(null); try { const next = await decideOverlay(overlay, decision, requestId(`${overlay.id}:${decision}:${overlay.revision}`)); if (live.current) setData(p => p ? { ...p, items: p.items.map(item => item.id === next.id ? next : item) } : p); } catch (e) { if (live.current) setError(e instanceof Error ? e.message : "Couldn't confirm that choice. Retry it."); } finally { if (live.current) setBusy(false); } };
  const reveal = async () => { setBusy(true); try { const result = await revealSkim(noteId, revisionId, requestId(`${revisionId}:reveal`)); if (live.current) setAnswer(result.answer); } catch (e) { if (live.current) setError(e instanceof Error ? e.message : "Couldn't reveal the answer."); } finally { if (live.current) setBusy(false); } };
  if (!enabled) return null;
  return <aside className="note-learning-panel" aria-label="Learning companion for this version">
    <h3>Read with your learning companion</h3><p className="muted">These marks belong to this exact version. Your stored page stays as written.</p>
    {error && <Notice notice={{ message: error }} />}
    {skim && <details><summary>Skim this version</summary><p>{skim.summary}</p>{skim.headings.length > 0 && <ul>{skim.headings.map((heading, i) => <li key={i}>{heading}</li>)}</ul>}{skim.diagram && <figure aria-label="Skim diagram as text"><figcaption>{skim.diagram.title || "Diagram from this version"} · text equivalent</figcaption><ol>{skim.diagram.nodes.map(node => <li key={node.id}>{node.label}{node.sub ? `: ${node.sub}` : ""}</li>)}</ol><ul>{skim.diagram.edges.map((edge, i) => <li key={i}>{skim.diagram!.nodes.find(n => n.id === edge.from)?.label ?? edge.from} → {skim.diagram!.nodes.find(n => n.id === edge.to)?.label ?? edge.to}{edge.label ? `: ${edge.label}` : ""}</li>)}</ul><p>{skim.diagram.text}</p></figure>}{skim.trap && <p className="callout">Watch for: {skim.trap}</p>}{skim.question && <div><p><strong>A question to keep in mind:</strong> {skim.question.text}</p>{answer === null ? <Button busy={busy} onClick={() => void reveal()}>Show skim answer</Button> : <p className="callout">{typeof answer === "object" ? JSON.stringify(answer) : String(answer)}</p>}</div>}{!skim.question && <p className="muted">No checked skim question is available for this version.</p>}<p className="muted">Opening or closing this summary does not generate more content.</p></details>}
    {data?.items.some(item => item.state === "unavailable") && <p className="muted">A teaching mark is unavailable because its supporting material was removed.</p>}
    {data && data.items.filter(item => !["dismissed", "unavailable"].includes(item.state)).map(item => <div className="callout" key={item.id}><strong>{item.kind.replaceAll("_", " ")}</strong><p>{item.text}</p><small>{item.supporting_refs.length ? `Based on ${item.supporting_refs.length} learning reference(s)` : "Suggested teaching mark"}</small>{item.state === "proposed" && <div className="form-actions"><Button disabled={busy} onClick={() => void decide(item, "accept")}>Keep this mark</Button><Button disabled={busy} onClick={() => void decide(item, "dismiss")}>Dismiss mark</Button></div>}</div>)}
    {data && data.items.length === 0 && <p className="muted">No personal teaching marks on this version yet.</p>}
  </aside>;
}
