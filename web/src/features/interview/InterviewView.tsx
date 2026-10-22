import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, listInterviews, listQuestions, newRequestId, startInterview } from "../../api/client";
import type { InterviewKind, InterviewLevel, InterviewSession } from "../../api/contracts";
import { Link, navigate, paths, type Route } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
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
  ];
  return <section className="page interview">
    <header className="page-header">
      <h1>Interview</h1>
      <p>Timed practice interviews from your own question bank, with feedback that quotes your answers.</p>
      <nav aria-label="Interview views" className="tabs">
        {tabs.map((tab) => <Link key={tab.id} to={tab.to} className="tab" aria-current={route.view === tab.id ? "page" : undefined}>{tab.label}</Link>)}
      </nav>
    </header>
    {route.view === "questions" ? <QuestionBank data={data} /> : <>
      <ReadinessPanel />
      <SessionSetup data={data} />
      <RecentSessions />
    </>}
  </section>;
}

function SessionSetup({ data }: { data: ShellData }) {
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
  const chosen = workspaceId || workspaces[0]?.id || "";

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
    if (!chosen || busy) return;
    setBusy(true); setError(null);
    try {
      const session = await startInterview({ workspace_id: chosen, kind, level, mode, hint_policy: hints, timebox_minutes: minutes, include_pending: includePending }, requestId);
      navigate(paths.interviewSession(session.id));
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't start the interview. Try again.");
    } finally { setBusy(false); }
  };

  return <section className="today-section" aria-labelledby="interview-setup-heading">
    <h2 id="interview-setup-heading">Start an interview</h2>
    {!workspaces.length && <p className="muted">Create a workspace first; each interview keeps its conversation in one.</p>}
    <form className="interview-setup" onSubmit={submit}>
      <Field label="Kind">
        <select value={kind} onChange={(e) => { const next = e.target.value as InterviewKind; change(setKind)(next); setMinutes(TIMEBOX[next]); }}>
          {KINDS.map((k) => <option key={k} value={k}>{KIND_TITLES[k]}</option>)}
        </select>
      </Field>
      <Field label="Level">
        <select value={level} onChange={(e) => change(setLevel)(e.target.value as InterviewLevel)}>
          <option value="basic">Basic</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option>
        </select>
      </Field>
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
      {workspaces.length > 1 && <Field label="Workspace">
        <select value={chosen} onChange={(e) => change(setWorkspaceId)(e.target.value)}>
          {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
        </select>
      </Field>}
      <label className="checkbox"><input type="checkbox" checked={includePending} onChange={(e) => change(setIncludePending)(e.target.checked)} /> Include questions still waiting for review</label>
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!chosen || available === 0 || minutes < 5 || minutes > 180}>Start interview</Button>
        {available === 0 && <span className="muted">No {KIND_TITLES[kind]} questions yet. <Link to={paths.questions}>Add or import some</Link>.</span>}
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
    </form>
  </section>;
}

const STATE_LABEL: Record<InterviewSession["state"], string> = {
  running: "Running", paused: "Paused", ended: "Ended", switched_to_tutoring: "Switched to tutoring",
};

function RecentSessions() {
  const [sessions, setSessions] = useState<InterviewSession[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    setError(null);
    try { setSessions(await listInterviews()); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load interviews."); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  return <section className="today-section" aria-labelledby="recent-interviews-heading">
    <h2 id="recent-interviews-heading">Your interviews</h2>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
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
