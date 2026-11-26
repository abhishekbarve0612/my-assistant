import { RoomHeading } from "../../ui/RoomHeading";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { getDsaProblem, getDsaThreadSession, listDsaProblems, memoryDsaProblem, openDsaProblem, pasteDsaProblem, startDsaSession, type DsaFailure, type DsaLanguage, type DsaMode, type DsaProblem, type DsaProblemSummary, type DsaStart } from "../../api/dsa";
import { readDraft, useStoredDraft } from "../../drafts";
import { Link, navigate, paths, useSearch } from "../../router";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { DsaLog } from "./DsaLog";
import { leetcodeUrl, ORIGIN, ProblemDetails } from "./ProblemDetails";
import "./dsa.css";

interface Setup { ref: string; problemId: string; workspace: string; mode: DsaMode; style: "live" | "real"; guidance: "ask_first" | "direct"; penPaper: boolean; language: DsaLanguage; minutes: string; pending: DsaStart | null }
const initial: Setup = { ref: "", problemId: "", workspace: "", mode: "tutor", style: "live", guidance: "ask_first", penPaper: false, language: "java", minutes: "", pending: null };
const LANGUAGES: Record<DsaLanguage, string> = { java: "Java", typescript: "TypeScript", python3: "Python 3", cpp: "C++", javascript: "JavaScript" };
const isSetup = (value: unknown): value is Setup => {
  if (!value || typeof value !== "object") return false;
  const v = value as Setup;
  return typeof v.ref === "string" && typeof v.problemId === "string" && typeof v.workspace === "string" && ["tutor", "interview"].includes(v.mode) && ["live", "real"].includes(v.style) && ["ask_first", "direct"].includes(v.guidance) && Object.hasOwn(LANGUAGES, v.language) && typeof v.penPaper === "boolean" && typeof v.minutes === "string" && (v.pending === null || typeof v.pending?.request_id === "string" && typeof v.pending.problem_id === "string" && typeof v.pending.workspace_id === "string" && ["tutor", "interview"].includes(v.pending.mode) && ["live", "real"].includes(v.pending.style) && ["ask_first", "direct"].includes(v.pending.guidance) && Object.hasOwn(LANGUAGES, v.pending.language) && typeof v.pending.pen_paper === "boolean" && (v.pending.timebox_minutes === undefined || Number.isInteger(v.pending.timebox_minutes) && v.pending.timebox_minutes >= 5 && v.pending.timebox_minutes <= 180));
};
const length = (s: string) => Array.from(s).length;

/** Intermediate history URL resolves its workspace through the authoritative thread session. */
function ResumePractice({ threadId }: { threadId: string }) {
  const [error, setError] = useState<string | null>(null); const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setError(null);
    getDsaThreadSession(threadId, controller.signal).then((s) => { if (!controller.signal.aborted) navigate(paths.thread(s.workspace_id, s.thread_id), { replace: true }); }, (e) => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Couldn't open this practice session."); });
    return () => controller.abort();
  }, [threadId, retry]);
  return <section className="page">{error ? <Notice notice={{ message: error, action: { label: "Retry practice", run: () => setRetry((n) => n + 1) } }} /> : <Loading label="Opening practice…" />}<Link to={paths.dsa}>DSA practice</Link></section>;
}

export function DsaView({ data, threadId = null }: { data: ShellData; threadId?: string | null }) {
  if (threadId) return <ResumePractice key={threadId} threadId={threadId} />;
  return <DsaHome data={data} />;
}

function DsaHome({ data }: { data: ShellData }) {
  const search = useSearch(); const query = new URLSearchParams(search);
  const from = query.get("from");
  const proposal = query.get("proposal");
  const store = useStoredDraft("dsa:setup", initial, isSetup); const setup = store.value;
  const [problem, setProblem] = useState<DsaProblem | null>(null);
  const [failure, setFailure] = useState<DsaFailure | null>(null);
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState<string | null>(null);
  const [paste, setPaste] = useState(query.get("paste") === "1"); const [capture, setCapture] = useState(false);
  const [memoryForm, setMemoryForm] = useState(false);
  const memoryTitle = useStoredDraft("dsa:memory-title", "", (v): v is string => typeof v === "string");
  const pasted = useStoredDraft(proposal ? `dsa:paste:proposal:${proposal}` : from ? `dsa:paste:chat:${from}` : "dsa:paste", { text: "", title: "" }, (v): v is { text: string; title: string } => !!v && typeof v === "object" && "text" in v && typeof v.text === "string" && "title" in v && typeof v.title === "string");
  const [saved, setSaved] = useState<DsaProblemSummary[]>([]);
  const [savedVisible, setSavedVisible] = useState(10);
  const timebox = setup.minutes.trim() ? Number(setup.minutes) : undefined;
  const timeboxError = setup.mode === "interview" && timebox !== undefined && (!Number.isInteger(timebox) || timebox < 5 || timebox > 180) ? "Use a whole number from 5 to 180, or leave this blank." : undefined;
  const controller = useRef<AbortController | null>(null); const locked = useRef(false);
  const mounted = useRef(true); useEffect(() => { mounted.current = true; return () => { mounted.current = false; controller.current?.abort(); }; }, []);
  const chosen = setup.workspace || data.workspaces?.[0]?.id || "";
  const presetProblem = query.get("problem"); const presetWorkspace = query.get("workspace");
  useEffect(() => {
    if (!proposal || pasted.status !== "empty") return;
    const proposed = readDraft(`dsa:chat-problem:${proposal}`, (value): value is string => typeof value === "string");
    if (proposed) pasted.setValue({ text: proposed, title: "" });
    setPaste(true);
  }, [proposal]);
  useEffect(() => {
    if (setup.pending) return;
    if (presetProblem || presetWorkspace) store.setValue((s) => ({ ...s, problemId: presetProblem ?? s.problemId, workspace: presetWorkspace ?? s.workspace }));
  }, [presetProblem, presetWorkspace]);
  useEffect(() => {
    const problemId = setup.pending?.problem_id || setup.problemId;
    if (!problemId) { setProblem(null); return; }
    if (problem?.id === problemId) return;
    setProblem(null);
    const read = new AbortController();
    getDsaProblem(problemId, read.signal).then((p) => { if (!read.signal.aborted) setProblem(p); }, (e) => { if (!read.signal.aborted) setError(e instanceof Error ? e.message : "Couldn't restore the problem. Your setup is kept."); });
    return () => read.abort();
  }, [setup.problemId, setup.pending?.problem_id]);
  const change = (fields: Partial<Setup>) => store.setValue((s) => ({ ...s, ...fields }));
  const run = async (name: string, work: (signal: AbortSignal) => Promise<void>) => {
    if (locked.current) return;
    locked.current = true; setBusy(name); setError(null); controller.current?.abort(); const current = new AbortController(); controller.current = current;
    try { await work(current.signal); }
    catch (e) { if (!current.signal.aborted && mounted.current) setError(e instanceof ApiError ? e.code === "route_missing" ? "DSA practice isn't available on this server yet. Your setup is kept; update the backend, then retry." : e.message : "Couldn't confirm that action. Your writing is kept."); }
    finally { locked.current = false; if (mounted.current) setBusy(null); }
  };
  const accept = (p: DsaProblem) => { setProblem(p); setFailure(null); setPaste(false); setMemoryForm(false); change({ problemId: p.id }); };
  const open = (ref = setup.ref) => run("open", async (signal) => {
    setProblem(null); change({ problemId: "" });
    const result = await openDsaProblem(ref.trim(), signal); if (signal.aborted) return;
    if (result.found) accept(result.problem); else { setFailure(result.failure); setProblem(null); change({ problemId: "" }); }
  });
  const start = (event?: FormEvent) => {
    event?.preventDefault();
    const minutes = setup.minutes.trim() ? Number(setup.minutes) : undefined;
    if (!setup.pending && (!problem || !data.workspaces?.some((w) => w.id === chosen) || setup.mode === "interview" && minutes !== undefined && (!Number.isInteger(minutes) || minutes < 5 || minutes > 180))) { setError("Choose a learning workspace and a timebox from 5 to 180 whole minutes."); return; }
    const payload = setup.pending ?? { workspace_id: chosen, problem_id: problem!.id, mode: setup.mode, style: setup.style, guidance: setup.guidance, pen_paper: setup.penPaper, language: setup.language, ...(setup.mode === "interview" && minutes !== undefined ? { timebox_minutes: minutes } : {}), request_id: newRequestId() };
    change({ pending: payload });
    void run("start", async (signal) => {
      try {
        const session = await startDsaSession(payload, signal); if (signal.aborted) return;
        store.clear();
        const next = new URLSearchParams({
          ...(session.mode === "tutor" && !session.pen_paper ? { editor: "1" } : {}),
          ...(from ? { from } : {}),
        });
        navigate(`${paths.thread(session.workspace_id, session.thread_id)}${next.size ? `?${next}` : ""}`);
      } catch (e) {
        // A refusal is confirmed; only an ambiguous dispatch seals the original intent.
        if (!signal.aborted && e instanceof ApiError && e.status >= 400 && e.status < 500) {
          store.setValue((s) => s.pending?.request_id === payload.request_id ? { ...s, pending: null } : s);
          if (e.status === 404) void data.reloadWorkspaces();
        }
        throw e;
      }
    });
  };
  const frozen = busy !== null || setup.pending !== null;
  return <section className="page dsa-home">
    <RoomHeading room="practice" title="DSA practice" description="Untangle a problem. Keep a record of your reasoning." />
    {from && chosen && <Link to={paths.thread(chosen, from)}>Back to chat</Link>}
    <form noValidate className="dsa-open" onSubmit={(e) => { e.preventDefault(); if (setup.ref.trim() && length(setup.ref) <= 300) void open(); }}>
      <Field label="Problem number, name or link" error={length(setup.ref) > 300 ? "Use 300 characters or fewer." : undefined}><input value={setup.ref} disabled={frozen} placeholder="485, Max Consecutive Ones, or a LeetCode link" onChange={(e) => change({ ref: e.target.value })} /></Field>
      <Button type="submit" variant="primary" busy={busy === "open"} disabled={frozen || !setup.ref.trim() || length(setup.ref) > 300}>Open problem</Button>
      {setup.ref && <Button disabled={frozen} onClick={() => change({ ref: "" })}>Clear reference</Button>}
    </form>
    {!paste && !failure && <Button variant="outline" disabled={frozen} onClick={() => setPaste(true)}>Paste a problem statement</Button>}
    {error && <Notice notice={{ message: error }} />}
    {setup.pending && <div className="dsa-caution"><p>A practice start is awaiting confirmation. Retry the original start to recover the same session.</p><Button variant="outline" disabled={busy !== null} onClick={() => start()}>Retry original start</Button></div>}
    {(store.status === "unavailable" || pasted.status === "unavailable") && <p role="status" className="muted">This browser couldn't store your writing. Keep this page open until the action is confirmed.</p>}
    {failure && <section className="dsa-recovery" aria-label="Problem recovery"><p>{failure.message}</p><div className="form-actions">{failure.ways.map((way) => way.way === "capture" ? <Button key={way.way} disabled={frozen} onClick={() => setCapture(true)}>Capture from Chrome</Button>
      : way.way === "paste" ? <Button key={way.way} disabled={frozen} onClick={() => setPaste(true)}>Paste statement</Button>
        : way.way === "memory" && failure.memory ? <Button key={way.way} disabled={frozen} onClick={() => void run("memory", async (signal) => { const p = await memoryDsaProblem({ title: failure.memory!.title, ...(failure.memory!.number ? { number: failure.memory!.number } : {}) }, signal); if (!signal.aborted) accept(p); })}>Confirm “{failure.memory.title}” from memory</Button>
          : way.way === "memory" ? <Button key={way.way} disabled={frozen} onClick={() => setMemoryForm(true)}>Use memory</Button>
            : way.way === "retry" ? <Button key={way.way} disabled={frozen} onClick={() => void open()}>Retry fetch</Button> : null)}</div>
      {!!failure.suggestions.length && <ul>{failure.suggestions.map((s, i) => <li key={i}><Button disabled={frozen} onClick={() => { change({ ref: s.number ? String(s.number) : s.title }); void open(s.number ? String(s.number) : s.title); }}>{s.title}</Button></li>)}</ul>}
    </section>}
    {memoryForm && <form noValidate className="dsa-paste" onSubmit={(e) => { e.preventDefault(); if (!memoryTitle.value.trim() || length(memoryTitle.value) > 200) return; void run("memory", async (signal) => { const title = memoryTitle.value.trim(); const number = /^\d{1,5}$/.test(setup.ref.trim()) && Number(setup.ref.trim()) > 0 ? Number(setup.ref.trim()) : undefined; const p = await memoryDsaProblem({ title, ...(number ? { number } : {}) }, signal); if (!signal.aborted) accept(p); }); }}>
      <p>The server couldn't identify a title to confirm. Enter the exact title from your screen. The problem will be labeled From memory.</p><Field label="Problem title to confirm" error={length(memoryTitle.value) > 200 ? "Use 200 characters or fewer." : undefined}><input disabled={frozen} value={memoryTitle.value} onChange={(e) => memoryTitle.setValue(e.target.value)} /></Field><Button type="submit" disabled={frozen || !memoryTitle.value.trim() || length(memoryTitle.value) > 200}>Confirm title and use memory</Button>
    </form>}
    {capture && <section className="dsa-recovery"><h2>Capture in desktop Chrome</h2><p>Open the problem in Chrome on your computer and use the existing capture extension. Return here after it is saved.</p>
      {leetcodeUrl(failure?.url ?? null) && <a href={leetcodeUrl(failure?.url ?? null)!} target="_blank" rel="noreferrer">Open problem in browser</a>}
      <Button disabled={frozen} onClick={() => void run("saved", async (signal) => { const items = await listDsaProblems(signal); if (!signal.aborted) { setSaved(items); setSavedVisible(10); } })}>Refresh saved problems</Button>
      <ul>{saved.slice(0, savedVisible).map((p) => <li key={p.id}><Button disabled={frozen} onClick={() => void run("saved-problem", async (signal) => { const found = await getDsaProblem(p.id, signal); if (!signal.aborted) { accept(found); setCapture(false); } })}>{p.label}</Button></li>)}</ul>{savedVisible < saved.length && <Button onClick={() => setSavedVisible((n) => n + 10)}>Load more saved problems</Button>}
    </section>}
    {paste && <form noValidate className="dsa-paste" onSubmit={(e) => { e.preventDefault(); if (!pasted.value.text.trim() || length(pasted.value.text) > 60000 || length(pasted.value.title) > 300) return; const snapshot = pasted.value; void run("paste", async (signal) => { const p = await pasteDsaProblem({ text: snapshot.text, title: snapshot.title }, signal); if (!signal.aborted) { accept(p); if (pasted.value === snapshot) pasted.clear(); } }); }}>
      <Field label="Problem title" error={length(pasted.value.title) > 300 ? "Use 300 characters or fewer." : undefined}><input disabled={frozen} value={pasted.value.title} onChange={(e) => pasted.setValue((s) => ({ ...s, title: e.target.value }))} /></Field>
      <Field label="Problem statement" error={length(pasted.value.text) > 60000 ? "Use 60,000 characters or fewer." : undefined}><textarea className="dsa-textarea" rows={10} disabled={frozen} value={pasted.value.text} onChange={(e) => pasted.setValue((s) => ({ ...s, text: e.target.value }))} /></Field>
      <Button type="submit" variant="primary" busy={busy === "paste"} disabled={frozen || !pasted.value.text.trim() || length(pasted.value.text) > 60000 || length(pasted.value.title) > 300}>Save statement</Button>
    </form>}
    {problem && <section className="dsa-setup" aria-label="Practice setup"><h2>{problem.label}</h2><p className="muted">{ORIGIN[problem.origin]}</p><details className="dsa-disclosure"><summary>Problem statement and constraints</summary><ProblemDetails problem={problem} /></details>
      <form noValidate onSubmit={start}>
        <ChoiceCards legend="Practice mode" name="dsa-mode" value={setup.mode} disabled={frozen} onChange={(mode) => change({ mode })} options={[{ id: "tutor", label: "Tutor", description: "Work through eleven steps, with questions before answers." }, { id: "interview", label: "Interview", description: "Practise under a timer, with quoted feedback afterward." }]} />
        <div className="dsa-setup-grid"><Field label="Learning workspace"><select value={chosen} disabled={frozen} onChange={(e) => change({ workspace: e.target.value })}><option value="">Choose a workspace</option>{data.workspaces?.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}</select></Field>
        <Field label="Code language"><select value={setup.language} disabled={frozen} onChange={(e) => change({ language: e.target.value as DsaLanguage })}>{Object.entries(LANGUAGES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></Field>
        {setup.mode === "interview" ? <><Field label="Interview style"><select value={setup.style} disabled={frozen} onChange={(e) => change({ style: e.target.value as Setup["style"] })}><option value="live">Live flags</option><option value="real">Real interview · feedback at the end</option></select></Field>
          <Field label="Timebox in minutes" error={timeboxError} hint="Leave blank for the server's difficulty-based default (25, 40 or 55 minutes)."><input type="number" min={5} max={180} step={1} disabled={frozen} value={setup.minutes} onChange={(e) => change({ minutes: e.target.value })} /></Field></>
          : <Field label="Tutor guidance"><select value={setup.guidance} disabled={frozen} onChange={(e) => change({ guidance: e.target.value as Setup["guidance"] })}><option value="ask_first">Ask first</option><option value="direct">Explain directly</option></select></Field>}
        </div>
        <label className="checkbox"><input type="checkbox" checked={setup.penPaper} disabled={frozen} onChange={(e) => change({ penPaper: e.target.checked })} />Use pen and paper</label>
        {data.workspaces === null && !data.workspacesError && <Loading label="Loading learning workspaces…" />}
        {data.workspaces?.length === 0 && <p className="muted">Create a <Link to="/workspaces">learning workspace</Link> before starting.</p>}
        {data.workspacesError && <Notice notice={{ message: data.workspacesError, action: { label: "Retry workspaces", run: () => void data.reloadWorkspaces() } }} />}
        {!setup.pending && <Button type="submit" variant="primary" busy={busy === "start"} disabled={frozen || !!timeboxError || !data.workspaces?.some((w) => w.id === chosen)}>Start practice</Button>}
      </form>
    </section>}
    <DsaLog />
  </section>;
}
