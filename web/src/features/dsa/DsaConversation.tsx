import type { Health, Thread } from "../../api/contracts";
import type { ReactNode } from "react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ConversationView } from "../conversation/ConversationView";
import { EditorLink } from "../editors/EditorLink";
import { Notice } from "../../ui/Notice";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { Button } from "../../ui/Button";
import { Link, navigate, paths, useSearch } from "../../router";
import { writeDraft } from "../../drafts";
import { useDsaSession } from "./useDsaSession";
import { formatClock, useCountdown } from "../interview/useCountdown";
import "./dsa.css";
const loadPanel = () => import("./DsaPanel");

/** DSA context surrounds the existing conversation; its stream and editor stay mounted. */
export function DsaConversation({ thread, providerMode, active, onThreadsChanged, headerActions, contextLabel }: { thread: Thread; providerMode: Health["provider_mode"]; active: boolean; onThreadsChanged?: () => void; headerActions?: ReactNode; contextLabel?: string }) {
  const control = useDsaSession(thread.id, active, thread.role === "dsa_tutor");
  const session = control.session;
  const search = useSearch();
  const query = new URLSearchParams(search);
  const [editorOpen, setEditorOpen] = useState(() => query.get("editor") === "1");
  const [editorPanel, setEditorPanel] = useState<HTMLElement | null>(null);
  const [chatPanel, setChatPanel] = useState<HTMLDivElement | null>(null);
  const [chatVersion, setChatVersion] = useState(0);
  const coding = !!session && session.mode === "tutor" && !session.pen_paper;
  const showEditor = coding && editorOpen;
  const from = query.get("from");
  const practicePath = (proposal?: string) => `/dsa?${new URLSearchParams({ workspace: thread.workspace_id, from: thread.id, ...(proposal ? { paste: "1", proposal } : {}) })}`;
  const [toolsOpen, setToolsOpen] = useState(() => !(window.matchMedia?.("(max-width: 760px)").matches ?? false));
  useLayoutEffect(() => {
    const media = window.matchMedia?.("(max-width: 760px)");
    if (!media) return;
    const resize = () => setToolsOpen(!media.matches);
    resize(); media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, [thread.id]);
  const remaining = useCountdown(session?.interview?.remaining_seconds ?? 0,
    !!session && session.state === "active" && session.interview?.state === "running" && active, control.expireClock);
  const previousMode = useRef(session?.mode);
  useEffect(() => {
    if (!session) return;
    const switched = previousMode.current === "interview" && session.mode === "tutor";
    previousMode.current = session.mode;
    if (switched) onThreadsChanged?.();
  }, [session?.mode, onThreadsChanged]);
  const [ordinalKey, setOrdinalKey] = useState("");
  const ordinals = new Set(ordinalKey ? ordinalKey.split(",").map(Number) : []);
  const special = !!session || thread.role === "dsa_tutor";
  const closed = control.contextStale ? "Couldn't confirm the current practice status. Refresh practice before continuing. Your draft is kept."
    : control.uncertain ? "Check the saved practice action before continuing. Your draft is kept."
    : session?.state === "ended" ? "This practice session has ended. Your unsent draft is kept on this device. Start a new session to practise again."
    : session?.mode === "interview" && (session.interview?.state !== "running" || control.clockExpired) ? "The interview is paused or has stopped. Your draft is kept; use the practice controls above."
      : special && (control.loading || !session) ? "Checking the practice session before continuing. Your draft is kept."
        : !session && thread.role === "interviewer" && control.loading ? "Checking the practice session…" : undefined;
  const showFlags = session && session.mode === "interview" && (session.style !== "real" || session.state === "ended");
  const sessionTools = session ? <details className="dsa-session-tools" open={toolsOpen} onToggle={event => setToolsOpen(event.currentTarget.open)}>
      <summary><span>Practice and editor tools</span><small>{control.error || control.uncertain ? "Needs attention · open tools" : session.state === "ended" ? "Practice ended" : session.mode === "tutor" ? `Tutor · Step ${session.step} of 11` : <><span role="timer" aria-label="Practice time left">{formatClock(remaining)}</span>{session.interview?.state === "paused" ? " · Paused" : " · Interview"}</>}</small></summary>
      <EditorLink key={session.id} kind="dsa" targetId={session.id} blocked={control.locked || control.turnRunning} revealFeedback={session.mode !== "interview" || session.style !== "real" || session.state === "ended"} />
      <DeferredPanel name="practice controls" load={loadPanel}>{(module) => <module.DsaPanel control={control} active={active} remaining={remaining} unanchoredFlags={session.flags.filter((f) => !ordinals.has(f.after_ordinal))}
        editorOpen={showEditor} setEditorOpen={setEditorOpen} editorPanel={editorPanel} chatPanel={chatPanel} onChatChanged={() => setChatVersion((n) => n + 1)} />}</DeferredPanel>
    </details> : control.error && <Notice notice={{ message: control.error, action: { label: "Retry practice context", run: () => void control.refresh() } }} />;
  return <div className={`${special ? "dsa-session-conversation" : "dsa-ordinary-conversation"}${showEditor ? " dsa-split" : ""}`}>
    {showEditor && <aside className="dsa-editor-panel" aria-label="Coding workspace" ref={setEditorPanel} />}
    <ConversationView sessionTools={sessionTools} thread={thread} providerMode={providerMode} active={active} closed={closed} sendLocked={control.busy ? "Recording your practice action. Your draft is kept." : undefined} onThreadsChanged={onThreadsChanged} headerActions={headerActions} contextLabel={contextLabel}
      externalMessagesVersion={chatVersion}
      composerAccessory={coding ? <div className="dsa-review-slot" ref={setChatPanel} /> : undefined}
      primaryAction={!special && thread.role !== "interviewer" ? <Link className="button button-ghost" to={practicePath()}>Practice a problem</Link> : coding ? <>
        {from && <Link className="button button-ghost" to={paths.thread(thread.workspace_id, from)}>Back to chat</Link>}
        {!showEditor && <Button variant="outline" onClick={() => setEditorOpen(true)}>{session.state === "ended" ? "View code and AI review" : "Open code editor"}</Button>}
      </> : undefined}
      outcomesVisible={!!session && (session.mode !== "interview" || session.style !== "real" || session.state === "ended") || thread.role !== "interviewer"}
      fixedRole={special ? session?.mode === "interview" ? "interviewer" : "dsa_tutor" : undefined} onTurnState={session ? control.onTurnState : undefined}
      onMessageOrdinals={session ? setOrdinalKey : undefined}
      activityVisible={thread.role === "interviewer" && (!session || session.mode === "interview" && session.style === "real" && session.state !== "ended") ? (a) => !["raise_flag", "record_check", "record_hint", "mark_step"].includes(a.name) : undefined}
      afterMessage={showFlags ? (item) => item.ordinal == null ? null : session.flags.filter((f) => f.after_ordinal === item.ordinal).map((flag, i) => <div className="dsa-flag" key={`${flag.at}:${i}`}><strong>{flag.category === "good_move" ? "Good move" : "Flag"}</strong> · <span>{flag.note}</span></div>) : !special && thread.role !== "interviewer" ? (item) =>
        item.role === "assistant" && item.messageId && item.state === "complete" && /\b(?:problem statement|coding challenge|given\b[\s\S]+?\b(?:return|output))\b/i.test(item.text)
          ? <Button className="dsa-chat-proposal" onClick={() => {
            writeDraft(`dsa:chat-problem:${item.messageId}`, item.text);
            navigate(practicePath(item.messageId ?? undefined));
          }}>Practice this problem</Button> : null : undefined} />
  </div>;
}
