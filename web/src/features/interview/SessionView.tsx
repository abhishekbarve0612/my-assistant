import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ApiError, getHealth, getInterview, interviewAction, newRequestId, type InterviewAction } from "../../api/client";
import type { Health, InterviewSession, Thread } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { ConversationView, type ConversationLive } from "../conversation/ConversationView";
import { EditorLink } from "../editors/EditorLink";
import { FeedbackPanel } from "./FeedbackPanel";
import { KIND_TITLES } from "./kinds";
import { formatClock, useCountdown } from "./useCountdown";
import { getDsaThreadSession } from "../../api/dsa";
import { navigate } from "../../router";

const LIVE = new Set<InterviewSession["state"]>(["running", "paused"]);

/** One interview: the server-timed clock and controls, the conversation, and then its feedback. */
export function SessionView({ sessionId }: { sessionId: string }) {
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [mode, setMode] = useState<Health["provider_mode"]>("demo");
  const [busy, setBusy] = useState<InterviewAction | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"end" | "switch" | null>(null);
  const [loading, setLoading] = useState(true);
  const [uncertain, setUncertain] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const pane = useRef<HTMLElement>(null);
  const locked = busy !== null || loading || uncertain;
  const [toolsOpen, setToolsOpen] = useState(() => !(window.matchMedia?.("(max-width: 760px)").matches ?? false));
  useLayoutEffect(() => {
    const media = window.matchMedia?.("(max-width: 760px)");
    if (!media) return;
    const resize = () => setToolsOpen(!media.matches);
    resize(); media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, [sessionId]);
  useEffect(() => {
    const element = pane.current;
    if (!session || !element || typeof ResizeObserver === "undefined") return;
    let compact: boolean | undefined;
    const resize = () => {
      const next = !!window.matchMedia?.("(max-width: 760px)").matches || element.clientHeight < 700;
      if (next !== compact) { compact = next; setToolsOpen(!next); }
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element); resize();
    return () => observer.disconnect();
  }, [sessionId, !!session]);

  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setLoading(true); setError(null);
    try {
      const found = await getInterview(sessionId, controller.signal);
      try {
        const practice = await getDsaThreadSession(found.thread_id, controller.signal);
        if (!controller.signal.aborted) { navigate(paths.thread(practice.workspace_id, practice.thread_id), { replace: true }); return; }
      } catch (e) {
        if (!(e instanceof ApiError && ["not_found", "route_missing"].includes(e.code))) throw e;
      }
      if (!controller.signal.aborted) { setSession(found); setUncertain(false); }
    }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't load the interview." })); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, [sessionId]);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  useEffect(() => { getHealth().then((h) => setMode(h.provider_mode)).catch(() => {}); }, []);

  // Coming back to the tab re-reads the server's clock.
  useEffect(() => {
    const shown = () => { if (document.visibilityState === "visible") void load(); };
    document.addEventListener("visibilitychange", shown);
    return () => document.removeEventListener("visibilitychange", shown);
  }, [load]);

  const running = session?.state === "running";
  const left = useCountdown(session?.remaining_seconds ?? 0, running, () => void load());

  if (error?.code === "not_found") {
    return <section className="page"><EmptyState title="Interview not found" action={<Link className="button button-outline" to={paths.interview}>All interviews</Link>}>The link may be wrong.</EmptyState></section>;
  }
  if (!session) {
    return <section className="page">{error ? <Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} /> : <Loading label="Opening the interview…" />}</section>;
  }

  const act = async (action: InterviewAction) => {
    if (writer.current || locked) return;
    reader.current?.abort();
    const controller = new AbortController(); writer.current = controller;
    setBusy(action); setNotice(null); setConfirm(null);
    try {
      const updated = await interviewAction(session.id, action, newRequestId(), controller.signal);
      if (controller.signal.aborted) return;
      reader.current?.abort(); setLoading(false); setSession(updated);
    }
    catch (failure) {
      if (controller.signal.aborted) return;
      setNotice(failure instanceof ApiError ? failure.message : "That didn't go through. Try again.");
      setUncertain(true); await load();
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(null); }
  };

  const live = LIVE.has(session.state);
  const hintsThisQuestion = session.events.filter((e) => e.kind === "hint" && e.question_id === session.question?.id).length;
  const thread: Thread = {
    id: session.thread_id, workspace_id: session.workspace_id, title: `${KIND_TITLES[session.kind]} interview`,
    role: session.state === "switched_to_tutoring" ? "tutor" : "interviewer", created_at: session.created_at,
  };
  const low = running && left <= 5 * 60;

  const interviewTools = <>
    {live && <div className="interview-controls">
        {session.state === "running" && session.hint_policy !== "none" && <Button type="button" variant="outline" disabled={locked} busy={busy === "hint"} onClick={() => void act("hint")}
          aria-describedby="hint-note">Ask for a hint</Button>}
        {session.state === "running"
          ? <Button type="button" disabled={locked} busy={busy === "pause"} onClick={() => void act("pause")}>Pause</Button>
          : <Button type="button" disabled={locked} variant="primary" busy={busy === "resume"} onClick={() => void act("resume")}>Resume</Button>}
        {session.state === "running" && <Button type="button" disabled={locked} busy={busy === "next"} onClick={() => void act("next")}>
          {session.question_number < session.question_count ? "Next question" : "Finish"}
        </Button>}
        <Button type="button" disabled={locked} onClick={() => setConfirm("switch")}>Switch to tutoring</Button>
        <Button type="button" disabled={locked} onClick={() => setConfirm("end")}>End interview</Button>
      </div>}
    {live && <p id="hint-note" className="muted interview-hint-note">
      {session.hint_policy === "none" ? "Hints are off for this interview." : `Hints are counted in your feedback. Used on this question: ${hintsThisQuestion}.`}
    </p>}
    {notice && <Notice notice={{ message: notice }} />}
    {error && <Notice notice={{ message: error.message, action: { label: "Retry interview", run: () => void load() } }} />}
    {loading && <Loading label="Checking the interview clock…" />}
    {(!live || session.mode === "practice") && <FeedbackPanel sessionId={session.id} live={live} />}
    <EditorLink key={session.id} kind="interview" targetId={session.id} blocked={busy !== null || session.state === "paused"} revealFeedback={session.state === "ended" || session.mode === "practice"} />
  </>;
  const sessionTools = <details className="conversation-context interview-session-tools" open={!live || toolsOpen} onToggle={event => { if (live) setToolsOpen(event.currentTarget.open); }}>
    <summary>{live ? "Interview and editor tools" : "Feedback and editor tools"}{(error || notice || uncertain) && <span className="muted"> · Needs attention</span>}</summary>
    <div className="interview-tools-content">{interviewTools}</div>
  </details>;

  // Spoken interviews: live voice reads each question aloud and takes spoken controls.
  const spoken: ConversationLive | undefined = running ? {
    vocabulary: [KIND_TITLES[session.kind], session.topic, session.question?.text].filter(Boolean).join(". "),
    announcement: session.question ? { key: `${session.id}:${session.question.id}`, text: `Question ${session.question_number}. ${session.question.text}` } : undefined,
    onCommand: async (command) => {
      if (command === "next") { await act("next"); return true; }
      if (command === "pause") { await act("pause"); return true; }
      // The hint is recorded, then the request itself is sent so the interviewer gives it.
      if (command === "hint" && session.hint_policy !== "none") await act("hint");
      return false;
    },
  } : undefined;

  return <section ref={pane} className={`page interview-session${live ? " is-live" : ""}`} aria-label={`${KIND_TITLES[session.kind]} interview`}>
    <header className="interview-bar">
      <div className="interview-bar-title">
        <Link to={paths.interview} className="eyebrow">Interview</Link>
        <h1>{KIND_TITLES[session.kind]} interview</h1>
        {live && <p className="muted">Question {session.question_number} of {session.question_count}{session.mode === "practice" ? " · Practice mode" : ""}</p>}
      </div>
      {live && <div className={`interview-timer${low ? " is-low" : ""}${session.state === "paused" ? " is-paused" : ""}`} role="timer" aria-label="Time left">
        {formatClock(running ? left : session.remaining_seconds)}
        {session.state === "paused" && <small>Paused</small>}
      </div>}
    </header>
    {live && session.question && <article className="card interview-question" aria-label="Current question" tabIndex={0}>
      <p className="eyebrow">Question {session.question_number}</p>
      <p>{session.question.text}</p>
    </article>}
    {session.state === "paused" && <p className="muted">The clock is stopped. Resume when you're ready; messages wait until then.</p>}
    {!live && <p className="muted" role="status">{endText(session)}</p>}
    <div className="interview-conversation">
      <ConversationView key={thread.id} thread={thread} providerMode={mode} sessionTools={sessionTools} live={spoken}
        emptyState={live ? <EmptyState title="Answer in your own words">Use the question above. Ask for clarification if you need it. To answer out loud, start live voice beside the message box.</EmptyState> : undefined}
        outcomesVisible={session.state === "ended" || session.mode === "practice"}
        closed={session.state === "ended" ? "The interview has ended, so its conversation is read-only." : session.state === "paused" ? "The interview is paused. Resume to continue your answer; your draft is kept." : undefined} />
    </div>
    {confirm && <Dialog title={confirm === "end" ? "End the interview?" : "Switch to tutoring?"} onClose={() => setConfirm(null)}>
      <p>{confirm === "end"
        ? "The clock stops and feedback on your answers so far is prepared. You can't add answers afterwards."
        : "The timed interview stops here and this thread carries on as tutoring, where the answer can be taught. Your answers so far still get feedback."}</p>
      <div className="form-actions">
        <Button type="button" variant="primary" busy={busy === confirm} onClick={() => void act(confirm)}>{confirm === "end" ? "End interview" : "Switch to tutoring"}</Button>
        <Button type="button" onClick={() => setConfirm(null)}>Keep going</Button>
      </div>
    </Dialog>}
  </section>;
}

function endText(session: InterviewSession): string {
  if (session.state === "switched_to_tutoring") return "You switched this interview to tutoring. Ask anything below.";
  switch (session.end_reason) {
    case "timebox": return "Time's up. The interview ended when the clock ran out.";
    case "questions_done": return "You answered every question. The interview has ended.";
    default: return "This interview has ended.";
  }
}
