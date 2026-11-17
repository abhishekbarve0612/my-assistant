import { RoomHeading } from "../../ui/RoomHeading";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, listInterviews, listQuestions, newRequestId, startInterview } from "../../api/client";
import type { InterviewKind, InterviewLevel, InterviewQuestion, InterviewSession } from "../../api/contracts";
import { Link, navigate, paths, useSearch, type Route } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { JobPrepView } from "./JobPrepView";
import { QuestionBank } from "./QuestionBank";
import { ReadinessPanel } from "./ReadinessPanel";
import { SessionView } from "./SessionView";
import { KIND_TITLES, KINDS, TIMEBOX } from "./kinds";
import { formatClock } from "./useCountdown";

type InterviewRoute = Extract<Route, { area: "interview" }>;

/** Interview practice: readiness, starting a session, recent sessions, and the question bank. */
export function InterviewView({ route, data }: { route: InterviewRoute; data: ShellData }) {
  if (route.view === "session") return <SessionView key={route.sessionId} sessionId={route.sessionId} />;
  const tabs = [
    { id: "home", label: "Practice", to: paths.interview },
    { id: "questions", label: "Question bank", to: paths.questions },
    { id: "jobs", label: "Job prep", to: paths.jobPreps },
  ];
  return <section className="page interview">
    <RoomHeading room="practice" title="Interview" description="A little rehearsal before the real conversation.">
      <nav aria-label="Interview views" className="tabs">
        {tabs.map((tab) => <Link key={tab.id} to={tab.to} className="tab" aria-current={route.view === tab.id ? "page" : undefined}>{tab.label}</Link>)}
      </nav>
    </RoomHeading>
    {route.view === "questions" ? <QuestionBank data={data} />
      : route.view === "jobs" ? <JobPrepView prepId={route.prepId} data={data} />
      : <InterviewHome data={data} />}
  </section>;
}

function InterviewHome({ data }: { data: ShellData }) {
  const [sessions, setSessions] = useState<InterviewSession[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    listInterviews().then(
      (found) => { if (live) { setSessions(found); setError(null); } },
      (failure) => { if (live) setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't load interviews." })); },
    );
    return () => { live = false; };
  }, [attempt]);
  const retry = () => setAttempt((value) => value + 1);

  if (error?.code === "route_missing") return <section className="interview-unavailable" aria-labelledby="interview-unavailable-heading">
    <h2 id="interview-unavailable-heading">Interview practice is unavailable</h2>
    <p>The running assistant server doesn't provide interview practice. Your conversations and library are still available. Retry after the server has been updated.</p>
    <div className="form-actions"><Button type="button" variant="outline" onClick={retry}>Retry</Button><Link className="button button-ghost" to="/workspaces">Open workspaces</Link></div>
  </section>;
  if (!sessions && !error) return <Loading label="Opening interview practice…" />;

  return <><ReadinessPanel /><SessionSetup data={data} /><RecentSessions sessions={sessions} error={error?.message ?? null} onRetry={retry} /></>;
}

function SessionSetup({ data }: { data: ShellData }) {
  const search = useSearch(); const query = new URLSearchParams(search);
  const questionId = query.get("question"); const requestedWorkspace = query.get("workspace");
  const [target, setTarget] = useState<InterviewQuestion | null>(null); const [targetError, setTargetError] = useState<string | null>(null);
  const workspaces = data.workspaces ?? [];
  const [workspaceId, setWorkspaceId] = useState("");
  const [kind, setKind] = useState<InterviewKind>("dsa");
  const [level, setLevel] = useState<InterviewLevel>("basic");
  const [mode, setMode] = useState<InterviewSession["mode"]>("interviewer");
  const [hints, setHints] = useState<InterviewSession["hint_policy"]>("on_request");
  const [minutes, setMinutes] = useState(TIMEBOX.dsa);
  const [includePending, setIncludePending] = useState(false);
  const [available, setAvailable] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [requestId, setRequestId] = useState(newRequestId);
  const chosen = workspaceId || requestedWorkspace || workspaces[0]?.id || "";
  const validWorkspace = workspaces.some((w) => w.id === chosen);
  const targetReady = !questionId || target?.id === questionId && !targetError;

  useEffect(() => {
    if (!questionId) { setTarget(null); setTargetError(null); return; }
    let live = true; setTarget(null); setTargetError(null); setRequestId(newRequestId()); setWorkspaceId("");
    listQuestions().then((items) => {
      if (!live) return;
      const q = items.find((q) => q.id === questionId && q.state !== "retired" && q.kind !== "unsorted");
      if (!q || q.kind === "unsorted") { setTargetError("The cited question isn't available. Choose another question explicitly."); return; }
      setTarget(q); setKind(q.kind); setLevel(q.level); setMode("practice"); setMinutes(TIMEBOX[q.kind]); setIncludePending(q.state === "pending");
    }, () => { if (live) setTargetError("Couldn't read the cited question. Reopen this link to check it again."); });
    return () => { live = false; };
  }, [questionId, requestedWorkspace]);

  useEffect(() => {
    let live = true;
    listQuestions({ kind }).then((items) => {
      if (live) setAvailable(items.filter((q) => q.state === "approved" || (includePending && q.state === "pending")).length);
    }).catch(() => { if (live) setAvailable(null); });
    return () => { live = false; };
  }, [kind, includePending]);

  const change = <T,>(set: (value: T) => void) => (value: T) => { set(value); setRequestId(newRequestId()); };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!validWorkspace || !targetReady || busy) return;
    setBusy(true); setError(null);
    try {
      const session = await startInterview({ workspace_id: chosen, kind, level, mode, hint_policy: hints, timebox_minutes: minutes, include_pending: includePending, ...(questionId ? { question_ids: [questionId] } : {}) }, requestId);
      navigate(paths.interviewSession(session.id));
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't start the interview. Try again.");
    } finally { setBusy(false); }
  };

  return <section className="today-section" aria-labelledby="interview-setup-heading">
    <h2 id="interview-setup-heading">Start an interview</h2>
    {questionId && <div className="card"><h3>Cited question</h3>{target?.id === questionId ? <p>{target.text}</p> : !targetError && <Loading label="Reading the cited question…" />}{targetError && <p role="alert">{targetError}</p>}{data.workspaces && !validWorkspace && <p role="alert">The linked learning workspace isn't available. Choose a workspace before starting.</p>}<Link to={paths.interview}>Choose another question</Link></div>}
    {!workspaces.length && <p className="muted">Create a workspace first; each interview keeps its conversation in one.</p>}
    <form className="interview-setup" onSubmit={submit}>
      <fieldset className="interview-field-group interview-focus"><legend>Topic and level</legend>
      <Field label="Kind">
        <select value={kind} disabled={!!questionId} onChange={(e) => { const next = e.target.value as InterviewKind; change(setKind)(next); setMinutes(TIMEBOX[next]); }}>
          {KINDS.map((k) => <option key={k} value={k}>{KIND_TITLES[k]}</option>)}
        </select>
      </Field>
      <Field label="Level">
        <select value={level} onChange={(e) => change(setLevel)(e.target.value as InterviewLevel)}>
          <option value="basic">Basic</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option>
        </select>
      </Field>
      </fieldset>
      <fieldset className="interview-field-group"><legend>Session preferences</legend>
      <Field label="Mode" hint={mode === "practice" ? "Short feedback after each answer." : "Feedback after the interview ends."}>
        <select value={mode} onChange={(e) => change(setMode)(e.target.value as InterviewSession["mode"])}>
          <option value="interviewer">Interview</option><option value="practice">Practice</option>
        </select>
      </Field>
      <Field label="Hints" hint="Hints you use are counted in the feedback.">
        <select value={hints} onChange={(e) => change(setHints)(e.target.value as InterviewSession["hint_policy"])}>
          <option value="on_request">When I ask</option><option value="none">Off</option>
        </select>
      </Field>
      <Field label="Minutes">
        <input type="number" min={5} max={180} value={minutes} onChange={(e) => change(setMinutes)(Number(e.target.value))} />
      </Field>
      {(workspaces.length > 1 || !!requestedWorkspace && !validWorkspace) && <Field label="Workspace">
        <select value={validWorkspace ? chosen : ""} onChange={(e) => change(setWorkspaceId)(e.target.value)}>
          {!validWorkspace && <option value="" disabled>Choose a learning workspace</option>}
          {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
        </select>
      </Field>}
      </fieldset>
      <label className="checkbox"><input type="checkbox" checked={includePending} onChange={(e) => change(setIncludePending)(e.target.checked)} /> Include questions still waiting for review</label>
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!validWorkspace || !targetReady || available === 0 || minutes < 5 || minutes > 180}>Start interview</Button>
        {available === 0 && <span className="muted">No {KIND_TITLES[kind]} questions yet. <Link to={paths.questions}>Add or import some</Link>.</span>}
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
    </form>
  </section>;
}

const STATE_LABEL: Record<InterviewSession["state"], string> = {
  running: "Running", paused: "Paused", ended: "Ended", switched_to_tutoring: "Switched to tutoring",
};

function RecentSessions({ sessions, error, onRetry }: { sessions: InterviewSession[] | null; error: string | null; onRetry: () => void }) {
  return <section className="today-section" aria-labelledby="recent-interviews-heading">
    <h2 id="recent-interviews-heading">Your interviews</h2>
    {error && <Notice notice={{ message: `Your interviews couldn't be loaded. ${error}`, action: { label: "Retry", run: onRetry } }} />}
    {!sessions && !error && <Loading />}
    {sessions?.length === 0 && <EmptyState title="No interviews yet">Start one above. Each keeps its own thread, timer, and feedback.</EmptyState>}
    {!!sessions?.length && <ul className="card-list single">{sessions.slice(0, 10).map((session) => <li key={session.id}>
      <Link className="card card-link interview-row" to={paths.interviewSession(session.id)}>
        <span><strong>{KIND_TITLES[session.kind]}</strong> · {session.question_count} {session.question_count === 1 ? "question" : "questions"}</span>
        <small>{STATE_LABEL[session.state]}{session.state === "running" || session.state === "paused" ? ` · ${formatClock(session.remaining_seconds)} left` : ""}</small>
      </Link>
    </li>)}</ul>}
  </section>;
}
