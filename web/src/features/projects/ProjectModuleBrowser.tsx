import { useEffect, useState } from "react";
import { getPracticeProject, getPracticeFile, getPracticeMap, type PracticeModule, type ProjectTask } from "../../api/projectPractice";
import { Loading, Notice } from "../../ui/Notice";
import { Button } from "../../ui/Button";
import { ReplyContent } from "../conversation/ReplyContent";
import { ProjectTaskWriter } from "./ProjectTaskWriter";
export function ProjectModuleBrowser({ projectId, workspaceId, onStart, locked, onTasksChanged }: { projectId: string; workspaceId: string; onStart: (task: ProjectTask) => void; locked: boolean; onTasksChanged: () => void }) {
  const [modules, setModules] = useState<PracticeModule[] | null>(null); const [error, setError] = useState(""); const [version, setVersion] = useState(0);
  useEffect(() => { const c = new AbortController(); setModules(null); setError(""); getPracticeProject(projectId, c.signal).then(p => { if (!c.signal.aborted) setModules(p.modules); }, () => { if (!c.signal.aborted) setError("Couldn't load the codebase modules."); }); return () => c.abort(); }, [projectId, version]);
  return <section className="today-section"><h2>Modules</h2><Notice notice={error ? { message: error, action: { label: "Retry modules", run: () => setVersion(v => v + 1) } } : null} />{!modules && !error && <Loading />}
    <ProjectMap projectId={projectId} />
    {modules?.map(m => <Module key={m.id} module={m} projectId={projectId} workspaceId={workspaceId} onStart={onStart} locked={locked} onTasksChanged={onTasksChanged} />)}
  </section>;
}
function Module({ module: m, projectId, workspaceId, onStart, locked, onTasksChanged }: { module: PracticeModule; projectId: string; workspaceId: string; onStart: (t: ProjectTask) => void; locked: boolean; onTasksChanged: () => void }) {
  const [opened, setOpened] = useState(false);
  return <details onToggle={e => { if (e.currentTarget.open) setOpened(true); }}><summary>{m.title}</summary><p>{m.summary}</p><p>Patterns: {m.shows.join(", ")}</p><p>Scope: {m.scope.join(", ")}</p>{opened && <>
    <ProjectMap projectId={projectId} moduleId={m.id} />
    <h3>Read the original</h3><p className="muted">This is reference code and may show an answer. Reading it does not complete a practice task.</p>
    <ol>{m.reading.map(path => <li key={path}><OriginalFile projectId={projectId} path={path} /></li>)}</ol>
    {!!m.reads_from.length && <ul>{m.reads_from.map((r, i) => <li key={i}><code>{r.path}</code> — {r.why}</li>)}</ul>}
    <p>Left out on purpose: {m.left_out.join(", ") || "None listed"}</p>
    <ProjectTaskWriter key={`${m.id}:${workspaceId}`} moduleId={m.id} workspaceId={workspaceId} onStart={onStart} locked={locked} onTasksChanged={onTasksChanged} />
  </>}</details>;
}
function ProjectMap({ projectId, moduleId }: { projectId: string; moduleId?: string }) {
  const [opened, setOpened] = useState(false); const [text, setText] = useState<string | null>(null); const [error, setError] = useState(false); const [version, setVersion] = useState(0);
  useEffect(() => { if (!opened) return; const c = new AbortController(); setError(false); getPracticeMap(projectId, moduleId, c.signal).then(r => { if (!c.signal.aborted) setText(r.text); }, () => { if (!c.signal.aborted) setError(true); }); return () => c.abort(); }, [opened, projectId, moduleId, version]);
  return <details onToggle={e => { if (e.currentTarget.open) setOpened(true); }}><summary>How it fits together</summary>{opened && (error ? <Notice notice={{ message: "Couldn't load the codebase map.", action: { label: "Retry map", run: () => setVersion(v => v + 1) } }} /> : text === null ? <Loading /> : <ReplyContent text={text} streaming={false} />)}</details>;
}
export function OriginalFile({ projectId, path }: { projectId: string; path: string }) {
  const [text, setText] = useState<string | null>(null); const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [version, setVersion] = useState(0); const [opened, setOpened] = useState(false);
  useEffect(() => { if (!opened) return; const c = new AbortController(); setBusy(true); setError(""); getPracticeFile(projectId, path, c.signal).then(r => { if (!c.signal.aborted) setText(r.text); }, () => { if (!c.signal.aborted) setError("Couldn't read this original file."); }).finally(() => { if (!c.signal.aborted) setBusy(false); }); return () => c.abort(); }, [opened, projectId, path, version]);
  return <><Button onClick={() => setOpened(v => !v)} aria-expanded={opened}>{opened ? `Close ${path}` : `Read ${path}`}</Button>{opened && <><Notice notice={error ? { message: error, action: { label: "Retry original file", run: () => setVersion(v => v + 1) } } : null} />{busy && text === null && <Loading />}{text !== null && <div className="original-code" tabIndex={0} role="region" aria-label={`Original ${path}`}><ol>{text.split("\n").map((line, i) => <li key={i}><code>{line || " "}</code></li>)}</ol></div>}</>}</>;
}
