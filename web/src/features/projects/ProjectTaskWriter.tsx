import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { getProjectDraft, listProjectDrafts, writeProjectTask, dropProjectDraft, type ProjectDraft, type ProjectDraftRequest, type ProjectTask } from "../../api/projectPractice";
import { readDraft, useStoredDraft } from "../../drafts";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
interface Writing { ask: string; pending: ProjectDraftRequest | null }
const valid = (v: unknown): v is Writing => {
  if (!v || typeof v !== "object" || !("ask" in v) || typeof v.ask !== "string" || !("pending" in v)) return false;
  const pending = v.pending;
  return pending === null || !!pending && typeof pending === "object" && ["workspace_id", "module_id", "ask", "request_id"].every(k => typeof (pending as Record<string, unknown>)[k] === "string");
};
export function ProjectTaskWriter({ moduleId, workspaceId, locked, onStart, onTasksChanged }: { moduleId: string; workspaceId: string; locked: boolean; onStart: (t: ProjectTask) => void; onTasksChanged: () => void }) {
  const key = `project-task-write:${workspaceId}:${moduleId}`;
  const writing = useStoredDraft<Writing>(key, { ask: "", pending: null }, valid);
  const [items, setItems] = useState<ProjectDraft[] | null>(null); const [error, setError] = useState(""); const [busy, setBusy] = useState(false); const [pollStopped, setPollStopped] = useState(false);
  const writer = useRef<AbortController | null>(null); const reader = useRef<AbortController | null>(null); const notify = useRef(onTasksChanged); notify.current = onTasksChanged;
  const load = useCallback(async () => { reader.current?.abort(); const c = new AbortController(); reader.current = c; setError(""); try { const all = await listProjectDrafts(c.signal); if (!c.signal.aborted) setItems(all.filter(d => d.module_id === moduleId && d.workspace_id === workspaceId && d.state !== "dropped")); } catch { if (!c.signal.aborted) setError("Couldn't load saved tasks. Your request is kept."); } }, [moduleId, workspaceId]);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  const waiting = items?.filter(d => d.state === "preparing").map(d => d.id).join(",") ?? "";
  useEffect(() => { if (!waiting) return; const c = new AbortController(); let reads = 0; let timer: ReturnType<typeof setTimeout>; setPollStopped(false);
    const poll = async () => { if (c.signal.aborted) return; try { const fresh = await Promise.all(waiting.split(",").map(id => getProjectDraft(id, c.signal))); if (c.signal.aborted) return; setItems(old => old?.map(d => fresh.find(f => f.id === d.id) ?? d) ?? fresh); if (fresh.some(d => d.state === "ready")) notify.current(); if (fresh.every(d => d.state !== "preparing")) return; } catch { if (c.signal.aborted) return; }
      if (++reads >= 24) { setPollStopped(true); return; } timer = setTimeout(() => void poll(), 2500); };
    timer = setTimeout(() => void poll(), 2500); return () => { c.abort(); clearTimeout(timer); };
  }, [waiting]);
  const send = async (payload: ProjectDraftRequest) => { if (writer.current || busy) return; const stored = readDraft(key, valid); if (stored?.pending && stored.pending.request_id !== payload.request_id) { writing.setValue(stored); setError("Another request is already pending. Check that request first."); return; }
    reader.current?.abort();
    const c = new AbortController(); writer.current = c; setBusy(true); setError(""); writing.setValue({ ask: payload.ask, pending: payload });
    try { const found = await writeProjectTask(payload, c.signal); if (c.signal.aborted) return; if (readDraft(key, valid)?.pending?.request_id === payload.request_id) writing.clear(); setItems(old => [found, ...(old ?? []).filter(d => d.id !== found.id)]); if (found.state === "ready") notify.current(); }
    catch (e) { if (!c.signal.aborted) { const unknown = !(e instanceof ApiError) || e.code === "offline" || e.status >= 500; if (!unknown) writing.setValue({ ask: payload.ask, pending: null }); setError(unknown ? "Couldn't confirm task preparation. Check the original request before asking for another task." : e.message); } }
    finally { writer.current = null; if (!c.signal.aborted) setBusy(false); }
  };
  const drop = async (draft: ProjectDraft) => { if (writer.current || busy) return; reader.current?.abort(); const c = new AbortController(); writer.current = c; setBusy(true); setError(""); try { const found = await dropProjectDraft(draft.id, c.signal); if (!c.signal.aborted) { setItems(old => old?.filter(d => d.id !== found.id) ?? []); notify.current(); } } catch { if (!c.signal.aborted) setError("Couldn't confirm dropping this task. Refresh saved tasks before trying again."); } finally { writer.current = null; if (!c.signal.aborted) setBusy(false); } };
  return <section className="today-section" aria-label="Tasks written for you"><h3>Write a task for this module</h3><p className="muted">Describe what to practise. This can use your configured model and spending limits. Ready tasks remain available in the reusable task list.</p><Notice notice={error ? { message: error } : null} />
    <form className="correct-form" noValidate onSubmit={e => { e.preventDefault(); if (!workspaceId || !writing.value.ask.trim() || writing.value.pending || busy) return; void send({ workspace_id: workspaceId, module_id: moduleId, ask: writing.value.ask.trim(), request_id: newRequestId() }); }}><Field label="What would you like to practise?"><textarea rows={2} maxLength={1000} value={writing.value.ask} disabled={busy || !!writing.value.pending} onChange={e => writing.setValue({ ask: e.target.value, pending: null })} /></Field><Button type="submit" disabled={!workspaceId || busy || !!writing.value.pending || !writing.value.ask.trim()}>Write me a task</Button></form>
    {!workspaceId && <p className="muted">Choose a learning workspace first.</p>}
    {writing.value.pending && <Button disabled={busy} onClick={() => void send(writing.value.pending!)}>Check original task request</Button>}
    {items === null && !error && <Loading label="Loading saved task drafts…" />}
    <Button disabled={busy} onClick={() => void load()}>Refresh saved tasks</Button>{pollStopped && <p role="status">Automatic checks paused. Refresh saved tasks to check again; nothing will be generated again.</p>}
    <p className="muted">Showing this module and workspace from the latest 100 saved task drafts.</p>
    {items?.map(d => <article className="project-intro" key={d.id}><h4>{d.task?.title ?? d.ask}</h4>{d.state === "preparing" && <p role="status">Writing it…</p>}{d.state === "no_model" && <p>Needs a model; <Link to="/settings#settings-models">choose one in Settings</Link>.</p>}{d.state === "rejected" && <><p>That task did not pass its checks.</p><details><summary>What went wrong</summary><p>{d.problem}</p></details><Button disabled={busy || !!writing.value.pending} onClick={() => void send({ workspace_id: workspaceId, module_id: moduleId, ask: d.ask, request_id: newRequestId() })}>Try writing another task</Button></>}{d.state === "ready" && d.task && <><p>{d.task.brief}</p>{!d.original_is_answer && <p>There is no single right answer here: the original shows how the module works now.</p>}<Button disabled={locked || busy || !!writing.value.pending} onClick={() => onStart(d.task!)}>Start {d.task.title}</Button></>}<Button disabled={busy} onClick={() => void drop(d)}>Drop prepared task</Button></article>)}
  </section>;
}
