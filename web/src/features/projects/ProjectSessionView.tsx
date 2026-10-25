import { useCallback, useEffect, useRef, useState } from "react";
import { endProjectTask, getProjectSession, type ProjectSession } from "../../api/projectPractice";
import { getWorkshop } from "../../api/client";
import type { Workshop } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Loading, Notice } from "../../ui/Notice";
import { WorkshopDetail } from "../workshops/WorkshopsView";
export function ProjectSessionView({ id }: { id: string }) {
  const [session, setSession] = useState<ProjectSession | null>(null); const [workshop, setWorkshop] = useState<Workshop | null>(null);
  const [error, setError] = useState(""); const [workshopError, setWorkshopError] = useState(""); const [loading, setLoading] = useState(true); const [busy, setBusy] = useState(false); const [confirm, setConfirm] = useState(false); const [checked, setChecked] = useState(false); const [status, setStatus] = useState("");
  const pending = useStoredDraft(`project-stop:${id}`, false, (v): v is boolean => typeof v === "boolean");
  const reader = useRef<AbortController | null>(null); const writer = useRef<AbortController | null>(null);
  const pendingRef = useRef(pending); pendingRef.current = pending;
  const load = useCallback(async () => { reader.current?.abort(); const c = new AbortController(); reader.current = c; setLoading(true); setError(""); setWorkshopError("");
    try { const s = await getProjectSession(id, c.signal); if (c.signal.aborted) return; setSession(s); if (s.state !== "active") pendingRef.current.clear(); else if (pendingRef.current.value) setChecked(true);
      try { const w = await getWorkshop(s.workshop.id, c.signal); if (!c.signal.aborted) setWorkshop(w); } catch { if (!c.signal.aborted) setWorkshopError("The task is available, but its workshop could not load. Retry without starting another task."); }
    } catch { if (!c.signal.aborted) setError("Couldn't open this project task."); } finally { if (!c.signal.aborted) setLoading(false); }
  }, [id]);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  const stop = async () => { if (writer.current || busy || loading || pending.value) return; const c = new AbortController(); writer.current = c; setBusy(true); setError(""); setChecked(false); pending.setValue(true);
    try { const s = await endProjectTask(id, c.signal); if (!c.signal.aborted) { setSession(s); pending.clear(); setConfirm(false); setWorkshop(null); setStatus("Task stopped. Your practice folder remains where it is."); } }
    catch { if (!c.signal.aborted) { setConfirm(false); setError("Couldn't confirm that the task stopped. Check saved task status before another action."); } }
    finally { writer.current = null; if (!c.signal.aborted) setBusy(false); }
  };
  const copy = async () => { try { if (!session || !navigator.clipboard?.writeText) throw new Error(); await navigator.clipboard.writeText(session.folder); setStatus("Folder path copied."); } catch { setStatus("Copy is unavailable. Select and copy the displayed folder path."); } };
  return <section className="page projects"><header className="page-header"><h1>{session?.title ?? "Project task"}</h1></header><Link to="/projects">All project tasks</Link>
    <Notice notice={error ? { message: error, action: { label: pending.value ? "Check saved task status" : "Retry task", run: () => void load() } } : null} />
    {!session && !error && <Loading />}{session && <><p>{session.state}{session.written_by === "assistant" && " · Written for you"}</p><p><code>{session.folder}</code></p><Button onClick={() => void copy()}>Copy folder path</Button><p>Open this folder in your editor. TASK.md contains the steps. Your original codebase is unchanged.</p><p>Work within: {session.scope.join(", ")}</p>{session.reading.length > 0 && <p>Read first: <code>{session.reading[0]}</code></p>}{session.stale && <p className="callout">The original task has changed or is unavailable. Your saved session and folder are retained.</p>}<Link className="button button-outline" to={paths.thread(session.workspace_id, session.thread_id)}>Open task chat</Link>
      <Button disabled={busy || loading} onClick={() => void load()}>Refresh task</Button>{session.state === "active" && <Button disabled={busy || loading || pending.value} onClick={() => setConfirm(true)}>Stop this task</Button>}
      <Notice notice={workshopError ? { message: workshopError, action: { label: "Retry workshop", run: () => void load() } } : null} />
      {workshop && session.state === "active" && !pending.value && <WorkshopDetail workshop={workshop} onChange={w => { setWorkshop(w); if (w.state === "finished") void load(); }} />}
    </>}
    {pending.value && <div className="callout"><p>An earlier stop request is unconfirmed. Nothing will be resent automatically.</p>{!error && <Button disabled={busy || loading} onClick={() => void load()}>Check saved task status</Button>}{checked && <Button disabled={busy || loading} onClick={() => { pending.clear(); setChecked(false); setError(""); }}>Still active; allow another stop</Button>}</div>}
    <p role="status">{status}</p>{confirm && <Dialog title={`Stop ${session?.title}?`} busy={busy} onClose={() => setConfirm(false)}><p>Your folder stays where it is. The task ends and its watched link stops reading files.</p><div className="form-actions"><Button disabled={busy} onClick={() => setConfirm(false)}>Keep working</Button><Button disabled={busy || pending.value} onClick={() => void stop()}>Stop task</Button></div></Dialog>}
  </section>;
}
