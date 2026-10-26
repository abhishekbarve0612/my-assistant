import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { listPracticeProjects, listProjectSessions, listProjectTasks, startProjectTask, type PracticeProject, type ProjectSession, type ProjectStart, type ProjectTask } from "../../api/projectPractice";
import { readDraft, useStoredDraft } from "../../drafts";
import { Link, navigate, paths, useSearch } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { ProjectSessionView } from "./ProjectSessionView";
import { ProjectWishes } from "./ProjectWishes";
import { ProjectModuleBrowser } from "./ProjectModuleBrowser";
import "./projects.css";

const validStart = (v: unknown): v is ProjectStart | null => v === null || !!v && typeof v === "object" && ["workspace_id", "task_id", "request_id"].every((key) => key in v && typeof (v as Record<string, unknown>)[key] === "string");

export function ProjectsView({ data, sessionId }: { data: ShellData; sessionId: string | null }) {
  return sessionId ? <ProjectSessionView key={sessionId} id={sessionId} /> : <ProjectCatalogue data={data} />;
}

function ProjectCatalogue({ data }: { data: ShellData }) {
  const search = useSearch(); const query = new URLSearchParams(search);
  const project = query.get("project") ?? ""; const kind = query.get("kind") ?? ""; const about = query.get("about") ?? ""; const workspace = query.get("workspace") ?? "";
  const [text, setText] = useState(about); useEffect(() => setText(about), [about]);
  const [projects, setProjects] = useState<PracticeProject[] | null>(null); const [tasks, setTasks] = useState<ProjectTask[] | null>(null);
  const [sessions, setSessions] = useState<{ items: ProjectSession[]; active: ProjectSession | null } | null>(null);
  const [error, setError] = useState<string | null>(null); const [sessionError, setSessionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true); const [status, setStatus] = useState(""); const [conflict, setConflict] = useState<string | null>(null);
  const [version, setVersion] = useState(0); const reader = useRef<AbortController | null>(null); const writer = useRef<AbortController | null>(null);
  const pending = useStoredDraft<ProjectStart | null>("projects:pending-start", null, validStart);
  const updateQuery = (patch: Record<string, string>) => { const next = new URLSearchParams(search); for (const [key, value] of Object.entries(patch)) { if (value) next.set(key, value); else next.delete(key); } navigate(`/projects${next.size ? `?${next}` : ""}`); };
  useEffect(() => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller; setLoading(true); setError(null); setTasks(null);
    Promise.all([listPracticeProjects(controller.signal), listProjectTasks({ ...(about ? { about } : {}), ...(project ? { project } : {}), ...(kind ? { kind } : {}) }, controller.signal)]).then(([p, t]) => { if (!controller.signal.aborted) { setProjects(p); setTasks(t); } }, (e) => { if (!controller.signal.aborted) setError(e instanceof ApiError ? e.message : "Couldn't load project tasks."); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [project, kind, about, version]);
  const refreshSessions = useCallback(async (signal?: AbortSignal) => {
    try { const found = await listProjectSessions(signal); if (!signal?.aborted) { setSessions(found); setSessionError(null); } }
    catch (e) { if (!signal?.aborted) setSessionError(e instanceof ApiError ? e.message : "Couldn't check active project tasks. Check before starting another."); }
  }, []);
  useEffect(() => { const controller = new AbortController(); void refreshSessions(controller.signal); return () => controller.abort(); }, [refreshSessions, version]);
  useEffect(() => () => writer.current?.abort(), []);
  const start = async (payload: ProjectStart) => {
    if (writer.current || busy) return;
    const persisted = readDraft("projects:pending-start", validStart);
    if (persisted && JSON.stringify(persisted) !== JSON.stringify(payload)) { pending.setValue(persisted); setError("An earlier start from another tab is still unconfirmed. Check that original request first."); return; }
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus(""); pending.setValue(payload);
    try {
      const session = await startProjectTask(payload, controller.signal); if (controller.signal.aborted) return;
      if (readDraft("projects:pending-start", validStart)?.request_id === payload.request_id) pending.clear();
      navigate(paths.projectSession(session.id));
    } catch (e) {
      if (!controller.signal.aborted) {
        const unknown = !(e instanceof ApiError) || e.code === "offline" || e.status >= 500;
        if (!unknown) pending.clear();
        if (e instanceof ApiError && typeof e.details.session_id === "string") setConflict(e.details.session_id);
        setError(unknown ? "Couldn't confirm that the task started. Check the original start request; its workspace, task and receipt are kept." : e.message);
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const startTask = (task: ProjectTask) => { if (!workspace || !data.workspaces?.some((w) => w.id === workspace) || pending.value || busy) return; void start({ workspace_id: workspace, task_id: task.id, request_id: newRequestId() }); };
  const locked = busy || !!pending.value || !workspace || !data.workspaces?.some((w) => w.id === workspace) || sessions === null || !!sessionError || !!sessions.active;
  return <section className="page projects">
    <header className="page-header"><h1>Project practice</h1><p>The assistant can offer a task when it fits your learning, or write a new one for you. You can also choose one here. Each task prepares a separate practice folder; the original codebase stays unchanged.</p></header>
    {sessions?.active && <ActiveSession session={sessions.active} />}
    <Notice notice={sessionError ? { message: sessionError, action: { label: "Check active project tasks", run: () => void refreshSessions() } } : null} />
    <Notice notice={error ? { message: error, action: pending.value ? undefined : { label: "Retry project tasks", run: () => setVersion((n) => n + 1) } } : null} />
    {conflict && <p><Link to={paths.projectSession(conflict)}>Go to the already open task</Link></p>}
    {pending.value && <div className="callout"><p>An original task start is unconfirmed. It will be checked with the same receipt; no different task will be started.</p><Button disabled={busy} onClick={() => void start(pending.value!)}>Check original task start</Button></div>}
    {pending.status === "unavailable" && <p className="muted">Start recovery cannot survive closing this page. Keep it open until confirmed.</p>}
    <Field label="Learning workspace"><select value={workspace} disabled={busy || !!pending.value} onChange={(e) => updateQuery({ workspace: e.target.value })}><option value="">Choose a workspace</option>{workspace && !data.workspaces?.some((w) => w.id === workspace) && <option value={workspace} disabled>Workspace unavailable</option>}{data.workspaces?.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}</select></Field>
    {data.workspacesError && <Notice notice={{ message: data.workspacesError, action: { label: "Retry workspaces", run: () => void data.reloadWorkspaces() } }} />}
    {data.workspaces?.length === 0 && <p><Link to="/workspaces">Create a learning workspace</Link> before starting a task.</p>}
    <form className="project-filters" noValidate onSubmit={(e) => { e.preventDefault(); updateQuery({ about: text.trim() }); }}>
      <Field label="Find a task"><input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} /></Field><Button type="submit" variant="outline">Search tasks</Button>{text && <Button onClick={() => { setText(""); updateQuery({ about: "" }); }}>Clear task search</Button>}
      <Field label="Codebase"><select value={project} onChange={(e) => updateQuery({ project: e.target.value, module: "" })}><option value="">All codebases</option>{projects?.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}</select></Field>
      <Field label="Task kind"><select value={kind} onChange={(e) => updateQuery({ kind: e.target.value })}><option value="">All kinds</option><option value="build">Build</option><option value="refactor">Refactor</option><option value="extend">Extend</option></select></Field>
    </form>
    {projects && !project && <section className="today-section" aria-label="Practice codebases"><h2>Explore a codebase</h2>{projects.map((p) => <article key={p.id} className="project-intro"><h3>{p.title}</h3><p>{p.summary}</p><p className="muted">{p.stack} · {p.modules} modules · {p.tasks} catalogue tasks</p><Button onClick={() => updateQuery({ project: p.id })}>Explore {p.title}</Button></article>)}</section>}
    {project && <ProjectModuleBrowser key={project} projectId={project} workspaceId={workspace} onStart={startTask} locked={locked} onTasksChanged={() => setVersion((v) => v + 1)} />}
    {loading && !error && <Loading label="Loading project tasks…" />}
    {tasks && <section className="today-section" aria-label="Available project tasks"><h2>Choose a task</h2><p className="muted">Up to 100 matching tasks returned by the server, including ready tasks written for you. Recently attempted tasks sort later.</p>{!tasks.length && <EmptyState title="No matching tasks">Change the search or ask for a new task inside a module.</EmptyState>}
      <div className="card-list single">{tasks.map((task) => <ProjectTaskCard key={task.id} task={task} locked={locked} onStart={() => startTask(task)} />)}</div>
    </section>}
    <ProjectWishes tasks={tasks ?? []} />
    {sessions && <details className="project-history"><summary>Task history ({sessions.items.length})</summary><p className="muted">Latest 100 sessions. Finished and stopped folders remain on your Mac.</p><ul className="plain-list">{sessions.items.map((s) => <li key={s.id}><Link to={paths.projectSession(s.id)}>{s.title}</Link> · {s.state} · {s.created_at.slice(0, 10)}</li>)}</ul></details>}
    <p role="status">{status}</p>
  </section>;
}

export function ActiveSession({ session }: { session: ProjectSession }) {
  return <section className="callout" aria-label="Active project task"><p>Working on: <strong>{session.title}</strong>{session.written_by === "assistant" && " · Written for you"}</p><Link className="button button-outline" to={paths.projectSession(session.id)}>Resume project task</Link></section>;
}
export function ProjectTaskCard({ task, locked, onStart }: { task: ProjectTask; locked: boolean; onStart: () => void }) {
  return <article id={`project-task-${encodeURIComponent(task.id)}`} className="card project-task" aria-label={task.title}><h3>{task.title}</h3><p className="muted">{task.project} · {task.module} · {task.kind} · About {task.minutes} min{task.done_recently ? " · Done recently" : ""}</p>{task.written_by === "assistant" && <p className="badge">Written for you</p>}<p>{task.brief}</p><p className="muted">Practise: {task.teaches.join(", ")}</p><details><summary>Task steps</summary><ol>{task.steps.map((s, i) => <li key={i}><strong>{s.title}</strong><p>{s.task}</p>{s.files.length > 0 && <p className="muted">Files: {s.files.join(", ")}</p>}</li>)}</ol></details><Button variant="outline" disabled={locked} onClick={onStart} aria-label={`Start ${task.title}`}>Prepare this task</Button></article>;
}
