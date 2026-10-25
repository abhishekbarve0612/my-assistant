import type { Health, Thread } from "../../api/contracts";
import { useState } from "react";
import { ConversationView } from "../conversation/ConversationView";
import { EditorLink } from "../editors/EditorLink";
import { Notice } from "../../ui/Notice";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { useDsaSession } from "./useDsaSession";
import "./dsa.css";
const loadPanel = () => import("./DsaPanel");

/** DSA context surrounds the existing conversation; its stream and editor stay mounted. */
export function DsaConversation({ thread, providerMode, active, onThreadsChanged }: { thread: Thread; providerMode: Health["provider_mode"]; active: boolean; onThreadsChanged?: () => void }) {
  const control = useDsaSession(thread.id, active, thread.role === "dsa_tutor");
  const session = control.session;
  const [ordinalKey, setOrdinalKey] = useState("");
  const ordinals = new Set(ordinalKey ? ordinalKey.split(",").map(Number) : []);
  const special = !!session || thread.role === "dsa_tutor";
  const closed = control.contextStale ? "Couldn't confirm the current practice status. Refresh practice before continuing. Your draft is kept."
    : control.uncertain ? "Check the saved practice action before continuing. Your draft is kept."
    : control.busy ? "Recording your practice action. Your draft is kept."
    : session?.state === "ended" ? "This practice session has ended. Your unsent draft is kept on this device. Start a new session to practise again."
    : session?.mode === "interview" && (session.interview?.state !== "running" || control.clockExpired) ? "The interview is paused or has stopped. Your draft is kept; use the practice controls above."
      : special && (control.loading || !session) ? "Checking the practice session before continuing. Your draft is kept."
        : !session && thread.role === "interviewer" && control.loading ? "Checking the practice session…" : undefined;
  const showFlags = session && session.mode === "interview" && (session.style !== "real" || session.state === "ended");
  return <div className={special ? "dsa-session-conversation" : "dsa-ordinary-conversation"}>
    {session && <EditorLink key={session.id} kind="dsa" targetId={session.id} blocked={control.locked || control.turnRunning} revealFeedback={session.mode !== "interview" || session.style !== "real" || session.state === "ended"} />}
    {session ? <DeferredPanel name="practice controls" load={loadPanel}>{(module) => <module.DsaPanel control={control} active={active} unanchoredFlags={session.flags.filter((f) => !ordinals.has(f.after_ordinal))} />}</DeferredPanel> : control.error && <Notice notice={{ message: control.error, action: { label: "Retry practice context", run: () => void control.refresh() } }} />}
    <ConversationView thread={thread} providerMode={providerMode} active={active} closed={closed} onThreadsChanged={onThreadsChanged}
      outcomesVisible={!!session && (session.mode !== "interview" || session.style !== "real" || session.state === "ended") || thread.role !== "interviewer"}
      fixedRole={special ? session?.mode === "interview" ? "interviewer" : "dsa_tutor" : undefined} onTurnState={session ? control.onTurnState : undefined}
      onMessageOrdinals={session ? setOrdinalKey : undefined}
      activityVisible={thread.role === "interviewer" && (!session || session.style === "real" && session.state !== "ended") ? (a) => !["raise_flag", "record_check", "record_hint", "mark_step"].includes(a.name) : undefined}
      afterMessage={showFlags ? (item) => item.ordinal == null ? null : session.flags.filter((f) => f.after_ordinal === item.ordinal).map((flag, i) => <div className="dsa-flag" key={`${flag.at}:${i}`}><strong>{flag.category === "good_move" ? "Good move" : "Flag"}</strong> · <span>{flag.note}</span></div>) : undefined} />
  </div>;
}
