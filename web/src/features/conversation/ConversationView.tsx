import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { listActions } from "../../api/client";
import type { Action, Health, Thread, ThreadRole, ToolActivity } from "../../api/contracts";
import { MaterialRefLink } from "../sources/MaterialRefLink";
import { ActionCard } from "./ActionCard";
import { FocusPanel } from "./FocusPanel";
import { LearnModeBar } from "../maps/LearnModeBar";
import { ModeBar } from "./ModeBar";
import { StudyRules } from "./StudyRules";
import { DrillBar } from "./DrillBar";
import { LearningCompanionPanel } from "../learning/LearningCompanionPanel";
import { ReplyContent } from "./ReplyContent";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { CompanionFace } from "../../ui/CompanionFace";
import { useAppearance } from "../../theme/appearance";
import { Dialog } from "../../ui/Dialog";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { useSpeechInput } from "./useSpeechInput";
import { useTurns, type ChatItem } from "./useTurns";
import { useStoredDraft } from "../../drafts";
import { turnCostLabel } from "../../spending/format";
import { useReplySpeech, type ReplySpeech } from "./useReplySpeech";
import { useRecordedInput } from "./useRecordedInput";
import { useMicrophoneOwner } from "./useMicrophoneOwner";
import { ActiveProjectSession } from "../projects/ActiveProjectSession";
import { EditorLink } from "../editors/EditorLink";
import { LivePanel } from "../voice/LivePanel";
import { liveSupported } from "../voice/microphone";
import type { LiveCommand } from "../voice/speakAsWritten";
import { useLiveVoice, type LiveReply } from "../voice/useLiveVoice";
import "./conversation-experience.css";
import { useConversationLayout } from "../workspaces/ConversationLayout";
import { isReadingWidth, ReadingWidthControl, type ReadingWidth } from "./ReadingWidth";

export const ROLES: { id: ThreadRole; label: string; description: string }[] = [
  { id: "study", label: "Study", description: "Explains, plans and checks in, in one conversation." },
  { id: "tutor", label: "Tutor", description: "Explains and checks understanding." },
  { id: "coach", label: "Coach", description: "Plans realistic next actions." },
  { id: "mentor", label: "Mentor", description: "Routine, habits, and how you're doing." },
  { id: "thinking_partner", label: "Thinking partner", description: "Helps you think a decision through; you decide." },
];

/** Labels for every role, including the interviewer, which only interview threads use. */
export const ROLE_LABELS: Record<ThreadRole, string> = {
  study: "Study", dsa_tutor: "DSA tutor", tutor: "Tutor", coach: "Coach", mentor: "Mentor", interviewer: "Interviewer", thinking_partner: "Thinking partner",
};

const MAX_MESSAGE = 8000;

/** What a page adds to live voice mode in its conversation (the interview's question and commands). */
export interface ConversationLive {
  /** Words the speech may contain, to help transcription. */
  vocabulary?: string;
  /** Spoken commands beyond "stop listening"; true when handled. */
  onCommand?: (command: LiveCommand) => boolean | Promise<boolean>;
  /** Read aloud once per key while live voice is on (the current interview question). */
  announcement?: { key: string; text: string };
}

/**
 * One thread's conversation. The role can change at any time; it applies from the next message
 * and never clears the history. With `closed`, the history is read-only and that text says why.
 */
export function ConversationView({ thread, providerMode, closed, sendLocked, active = true, onThreadsChanged, fixedRole, sessionTools, emptyState, afterMessage, onTurnState, activityVisible, onMessageOrdinals, outcomesVisible = thread.role !== "interviewer", headerActions, contextLabel, live, rehearsalRevision, primaryAction, composerAccessory, externalMessagesVersion }: {
  thread: Thread; providerMode: Health["provider_mode"]; closed?: string; sendLocked?: string; active?: boolean; onThreadsChanged?: () => void;
  fixedRole?: ThreadRole; afterMessage?: (item: ChatItem) => ReactNode; onTurnState?: (running: boolean) => void;
  sessionTools?: ReactNode;
  emptyState?: ReactNode;
  activityVisible?: (activity: ToolActivity) => boolean;
  onMessageOrdinals?: (ordinals: string) => void;
  outcomesVisible?: boolean;
  headerActions?: ReactNode; contextLabel?: string;
  live?: ConversationLive;
  rehearsalRevision?: number;
  primaryAction?: ReactNode;
  composerAccessory?: ReactNode;
  externalMessagesVersion?: number;
}) {
  const turns = useTurns(thread.id, rehearsalRevision);
  const seenExternalVersion = useRef(externalMessagesVersion);
  useEffect(() => {
    if (seenExternalVersion.current === externalMessagesVersion) return;
    seenExternalVersion.current = externalMessagesVersion;
    void turns.reload();
  }, [externalMessagesVersion, turns.reload]);
  const { style } = useAppearance();
  const { focused, setFocused } = useConversationLayout();
  const width = useStoredDraft<ReadingWidth>("conversation-width", "wide", isReadingWidth);
  const [readingOpen, setReadingOpen] = useState(false);
  const [optionsOpen, setOptionsOpen] = useState(false);
  useEffect(() => { if (focused || !active) setOptionsOpen(false); }, [focused, active]);
  const setWidth = (value: ReadingWidth) => {
    const log = messages.current;
    const anchor = log && [...log.querySelectorAll<HTMLElement>(".message")].find(item => item.getBoundingClientRect().bottom > log.getBoundingClientRect().top);
    const offset = anchor && log ? anchor.getBoundingClientRect().top - log.getBoundingClientRect().top : 0;
    width.setValue(value);
    requestAnimationFrame(() => {
      if (!log) return;
      if (following.current) log.scrollTop = log.scrollHeight;
      else if (anchor?.isConnected) log.scrollTop += anchor.getBoundingClientRect().top - log.getBoundingClientRect().top - offset;
    });
  };
  const [learningVersion, setLearningVersion] = useState(0);
  const [mode, setMode] = useState(thread.mode ?? "chat");
  useEffect(() => { setMode(thread.mode ?? "chat"); }, [thread.id, thread.mode]);
  const [role, setRole] = useState<ThreadRole>(thread.role);
  const previousThreadRole = useRef(thread.role);
  useEffect(() => {
    if (previousThreadRole.current !== thread.role) {
      previousThreadRole.current = thread.role;
      setRole(thread.role);
    }
  }, [thread.role]);
  const stored = useStoredDraft(`conversation:${thread.id}`, "", (value): value is string => typeof value === "string");
  const { value: draft, setValue: setDraft } = stored;
  const storedRef = useRef(stored);
  storedRef.current = stored;
  const liveDraft = useStoredDraft(`conversation-live:${thread.id}`, "", (value): value is string => typeof value === "string");
  const liveDraftRef = useRef(liveDraft); liveDraftRef.current = liveDraft;
  const input = useRef<HTMLTextAreaElement>(null);
  const messages = useRef<HTMLDivElement>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  useEffect(() => {
    if (window.location.hash === "#explanation-preferences") { setOptionsOpen(false); setSettingsSeen(true); setSettingsOpen(true); }
  }, [thread.id]);
  const [settingsSeen, setSettingsSeen] = useState(false);
  const following = useRef(true);
  const [atLatest, setAtLatest] = useState(true);
  const readingAnchor = useRef<{ element: HTMLElement; offset: number } | null>(null);
  useEffect(() => {
    const log = messages.current;
    if (!log || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (following.current) log.scrollTop = log.scrollHeight;
      else {
        const anchor = readingAnchor.current;
        if (anchor?.element.isConnected) log.scrollTop += anchor.element.getBoundingClientRect().top - log.getBoundingClientRect().top - anchor.offset;
      }
    });
    observer.observe(log);
    return () => observer.disconnect();
  }, []);
  const speech = useSpeechInput((text) => setDraft((previous) => (previous ? `${previous.trimEnd()} ${text}` : text)));
  const voice = useReplySpeech(active);
  const recording = useRecordedInput(!!voice.data?.settings.enabled && voice.data.server.configured && voice.data.server.reachable && !voice.data.server.fallback,
    voice.data?.settings.language ?? null, (text) => setDraft((previous) => previous ? `${previous.trimEnd()} ${text}` : text));
  const claimMicrophone = useMicrophoneOwner(`chat:${thread.id}`, () => { recording.cancel(); speech.cancel(); voice.stop(); liveVoice.end(); });
  const interview = (fixedRole ?? thread.role) === "interviewer";
  const latestReply = useMemo<LiveReply | null>(() => {
    const item = [...(turns.items ?? [])].reverse().find((i) => i.role === "assistant");
    return item ? { key: item.key, text: item.text, done: item.state !== "streaming" } : null;
  }, [turns.items]);
  const server = voice.data?.server;
  const liveAvailable = !!voice.data?.settings.enabled && !!server?.configured && server.reachable && !server.fallback && liveSupported();
  const liveVoice = useLiveVoice({
    available: liveAvailable, active, closed, settings: voice.data?.settings ?? null, server: voice.data?.server, interview, latestReply,
    send: (text, seconds) => { following.current = true; setAtLatest(true); return turns.send(text, fixedRole ?? role, true, seconds); },
    stopReply: () => turns.stop(),
    vocabulary: live?.vocabulary,
    onCommand: (command) => {
      if (command === "repeat_question" && live?.announcement) { liveVoice.say(live.announcement.text); return true; }
      return live?.onCommand?.(command) ?? false;
    },
    onUnsent: (text) => {
      const before = storedRef.current.value;
      const after = before ? `${before.trimEnd()} ${text}` : text;
      turns.recordDraftRecovery(text, before, after);
      setDraft(after);
    },
  });
  const startLive = () => {
    claimMicrophone(); speech.cancel(); recording.cancel(); voice.stop();
    following.current = true; setAtLatest(true);
    void liveVoice.start();
  };
  // Live voice reads the interview's question once when it reaches it.
  const announced = useRef(new Set<string>());
  const announcement = live?.announcement;
  useEffect(() => {
    if (!announcement || liveVoice.phase !== "listening" || announced.current.has(announcement.key)) return;
    announced.current.add(announcement.key);
    liveVoice.say(announcement.text);
  }, [announcement?.key, announcement?.text, liveVoice.phase, liveVoice.say]);
  useEffect(() => { if (!active || closed || sendLocked || turns.sending || turns.running) recording.cancel(); }, [active, closed, sendLocked, turns.sending, turns.running, recording.cancel]);
  useEffect(() => { if (recording.supported) speech.cancel(); }, [recording.supported, speech.cancel]);
  const streamingReplies = useRef(new Set<string>());
  const automaticReplies = useRef(new Set<string>());
  useEffect(() => {
    for (const item of turns.items ?? []) {
      if (item.role !== "assistant") continue;
      if (item.state === "streaming") streamingReplies.current.add(item.key);
      if (!streamingReplies.current.has(item.key)) continue;
      if (voice.data?.settings.enabled && voice.data.settings.auto_read && active && !liveVoice.live) {
        if (!automaticReplies.current.has(item.key)) {
          automaticReplies.current.add(item.key);
          voice.play(item.key, item.text, item.state !== "streaming");
        }
      }
      voice.update(item.key, item.text, item.state !== "streaming");
      if (item.state !== "streaming") streamingReplies.current.delete(item.key);
    }
  }, [turns.items, voice.data, voice.play, voice.update, active, liveVoice.live]);
  useEffect(() => { if (turns.sending || liveVoice.live) voice.stop(); }, [turns.sending, liveVoice.live, voice.stop]);
  useEffect(() => { voice.stop(); streamingReplies.current.clear(); automaticReplies.current.clear(); }, [thread.id, voice.stop]);
  const tooLong = Array.from(draft).length > MAX_MESSAGE;
  const proposed = useProposedActions(thread.workspace_id, turns.items);
  const finished = turns.items?.filter((i) => i.messageId && i.role === "assistant").length ?? 0;
  const activityState = turns.items?.flatMap((i) => i.activities.map((a) => `${a.call_id}:${a.state}`)).join(",") ?? "";
  const turnListener = useRef(onTurnState); turnListener.current = onTurnState;
  const ordinalListener = useRef(onMessageOrdinals); ordinalListener.current = onMessageOrdinals;
  const ordinalKey = turns.items?.flatMap((i) => i.ordinal == null ? [] : [i.ordinal]).join(",") ?? "";
  useEffect(() => { ordinalListener.current?.(ordinalKey); }, [ordinalKey, onMessageOrdinals]);
  useEffect(() => { turnListener.current?.(turns.sending || turns.running !== null || !!turns.notice?.pending); }, [turns.sending, turns.running, turns.notice?.pending, finished, activityState]);
  useEffect(() => { if (fixedRole && !turns.running && finished) void turns.syncOrdinals(); }, [fixedRole, turns.running, finished, turns.syncOrdinals]);

  useLayoutEffect(() => {
    const textarea = input.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
  }, [draft]);

  useEffect(() => {
    if (active && turns.items?.length && following.current && messages.current) messages.current.scrollTop = messages.current.scrollHeight;
  }, [active, turns.items]);
  useEffect(() => { if (!active || closed || sendLocked || turns.sending || turns.running) speech.cancel(); }, [active, closed, sendLocked, turns.sending, turns.running, speech.cancel]);

  // After a refresh, keep answering in the role the conversation last used.
  const restored = useRef(false);
  useEffect(() => {
    if (restored.current || !turns.items || fixedRole) return;
    restored.current = true;
    const last = [...turns.items].reverse().find((item) => item.role === "assistant" && item.answeredAs);
    // An interview thread answers only as the interviewer, and nothing else does.
    if (last?.answeredAs && last.answeredAs !== "interviewer" && thread.role !== "interviewer") setRole(last.answeredAs);
  }, [turns.items, thread.role, fixedRole]);

  const submit = async () => {
    if (!active || closed || sendLocked || !draft.trim() || tooLong) return;
    claimMicrophone();
    speech.cancel();
    recording.cancel();
    voice.stop();
    following.current = true; setAtLatest(true);
    const sent = draft;
    if (await turns.send(sent, fixedRole ?? role) && storedRef.current.value === sent) storedRef.current.clear();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {
      event.preventDefault();
      void submit();
    }
  };

  const busy = turns.sending || turns.running !== null || !!sendLocked || !!turns.notice?.recovery;
  const retryPending = async () => {
    speech.cancel();
    recording.cancel(); voice.stop();
    const pending = turns.notice?.pending;
    if (!pending || !await turns.send(pending.text, pending.role, pending.spoken, pending.spokenSeconds)) return;
    if (pending.recoveredDraft) {
      if (storedRef.current.value === pending.recoveredDraft.after) {
        if (pending.recoveredDraft.before) setDraft(pending.recoveredDraft.before);
        else storedRef.current.clear();
      }
    } else if (pending.spoken) {
      if (liveDraftRef.current.value.trim() === pending.text) liveDraftRef.current.clear();
    } else if (storedRef.current.value.trim() === pending.text) storedRef.current.clear();
  };

  return <div className={`conversation${focused ? " conversation-focused" : ""}`} data-width={width.value}>
    {focused && <Button className="icon-button focus-menu-trigger" aria-label="Reading options" title="Reading options" aria-haspopup="dialog" onClick={() => setReadingOpen(true)}><Icon name="menu" /></Button>}
    {readingOpen && focused && <Dialog dismissOnBackdrop title="Reading options" className="reading-options-dialog" onClose={() => setReadingOpen(false)}>
      <ReadingWidthControl value={width.value} onChange={setWidth} />
      {width.status === "unavailable" && <p className="muted" role="status">This width applies for now; browser storage is unavailable.</p>}
      <Button variant="outline" onClick={() => { setReadingOpen(false); setFocused(false); }}>Exit Focus</Button>
    </Dialog>}
    <div className="conversation-bar" hidden={focused}>
      <div className="conversation-heading">{style === "companion" && <CompanionFace size={32} mood={busy ? "thinking" : "calm"} />}{contextLabel && <span className="conversation-workspace">{contextLabel}</span>}<h2 className="conversation-title">{thread.title}</h2></div>
      {primaryAction}
      <Button className="icon-button conversation-options-trigger" aria-label="Conversation options" title="Conversation options" aria-haspopup="dialog" onClick={() => setOptionsOpen(true)}><Icon name="more" /></Button>

      <p id={`role-help-${thread.id}`} className="sr-only">Changes who answers your next message. Earlier messages stay.</p>
      {!interview && role === "thinking_partner" && <p className="role-description">Think through options and trade-offs. The choice stays yours.</p>}
    </div>

      {optionsOpen && active && <Dialog dismissOnBackdrop title="Conversation options" className="conversation-options-dialog" onClose={() => setOptionsOpen(false)}>
      <div className="conversation-header-controls">
      {!interview && !fixedRole && <div className="field conversation-role-select">
        <label htmlFor={`role-select-${thread.id}`}>Reply as</label>
        <select id={`role-select-${thread.id}`} value={role} onChange={event => setRole(event.target.value as ThreadRole)} aria-describedby={`role-help-${thread.id}`}>
          {ROLES.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </div>}
      {!fixedRole && thread.role !== "interviewer" && <Button aria-haspopup="dialog" onClick={() => { setOptionsOpen(false); setSettingsSeen(true); setSettingsOpen(true); }}><Icon name="settings" size={18} /><span>Conversation settings</span></Button>}
      <div onClick={event => { if ((event.target as HTMLElement).closest("button")) setOptionsOpen(false); }}>{headerActions}</div>
      <ReadingWidthControl value={width.value} onChange={setWidth} />
      </div>
      </Dialog>}

    <div className="conversation-session-tools" hidden={focused}>
      {sessionTools}
      {!closed && (thread.role === "study" || thread.role === "tutor") && <ModeBar thread={thread} mode={mode} onMode={setMode} hint={turns.suggest ?? null} onHandled={turns.clearSuggest} disabled={busy} />}
      {!closed && (thread.role === "study" || thread.role === "tutor") && mode === "drill" && <DrillBar threadId={thread.id} refreshKey={finished} />}
      {!closed && (thread.role === "study" || thread.role === "tutor") && <StudyRules threadId={thread.id} workspaceId={thread.workspace_id} suggested={turns.suggest?.rule ?? null} onSuggestionHandled={turns.clearSuggest} />}
      {!closed && (thread.role === "study" || thread.role === "tutor") && <LearnModeBar threadId={thread.id} refreshKey={`${finished}:${learningVersion}`} />}
      {!closed && ["study", "tutor", "coach"].includes(thread.role) && <LearningCompanionPanel key={thread.id} threadId={thread.id} workspaceId={thread.workspace_id} refreshKey={finished} onLearnChange={() => setLearningVersion(v => v + 1)} />}
    </div>
    {!fixedRole && thread.role !== "interviewer" && settingsSeen && <Dialog dismissOnBackdrop title="Conversation settings" open={settingsOpen && active} onClose={() => setSettingsOpen(false)} className="thread-settings-dialog">
    <p className="muted thread-settings-intro">{thread.title} · Settings stay available whenever you need them.</p>
    {!closed && <FocusPanel workspaceId={thread.workspace_id} threadId={thread.id} refreshKey={finished} onThreadsChanged={onThreadsChanged} />}

    {!closed && active && <ActiveProjectSession workspaceId={thread.workspace_id} hideWhenEmpty />}
    <EditorLink key={thread.id} kind="thread" targetId={thread.id} blocked={busy} />
    </Dialog>}
    <div className="message-pane">
    <div ref={messages} className="messages" role="log" aria-label="Conversation" aria-live="off" onScroll={(event) => {
      const log = event.currentTarget;
      const latest = log.scrollHeight - log.scrollTop - log.clientHeight <= 64;
      following.current = latest; setAtLatest(latest);
      const first = [...log.querySelectorAll<HTMLElement>(".message")].find(item => item.getBoundingClientRect().bottom > log.getBoundingClientRect().top);
      readingAnchor.current = !latest && first ? { element: first, offset: first.getBoundingClientRect().top - log.getBoundingClientRect().top } : null;
    }}>
      {turns.items === null && !turns.loadError && <Loading label="Loading the conversation…" />}
      {turns.loadError && <Notice notice={{ message: turns.loadError, action: { label: "Retry", run: () => void turns.reload() } }} />}
      {turns.items?.length === 0 && (emptyState ?? <EmptyState title="Ask anything about this subject">
        Ask for an example, more depth, or a hint.
      </EmptyState>)}
      {turns.items?.map((item) => <Fragment key={item.key}><MessageItem item={item}
        actions={item.messageId ? proposed.byMessage.get(item.messageId) : undefined} onAction={proposed.update} voice={voice} activityVisible={activityVisible} outcomesVisible={outcomesVisible} recoveryBlocked={busy || !!closed || !active || !!turns.notice?.recovery || !!turns.notice?.pending} onRecover={() => { claimMicrophone(); speech.cancel(); recording.cancel(); voice.stop(); void turns.recover(item.recovery); }} onRead={() => { claimMicrophone(); speech.cancel(); recording.cancel(); liveVoice.end(); }} />{afterMessage?.(item)}</Fragment>)}
    </div>
    {!atLatest && <div className="latest-messages"><Button type="button" variant="outline" onClick={() => {
      following.current = true; setAtLatest(true);
      if (messages.current) messages.current.scrollTop = messages.current.scrollHeight;
    }}>Jump to latest</Button></div>}
    </div>
    <p className="sr-only" aria-live="polite">{turns.announcement}</p>

    {(voice.error || voice.notice || liveVoice.error || liveVoice.notice) && <div className="voice-notices">
      {voice.error && <Notice notice={{ message: voice.error, action: { label: "Dismiss voice notice", run: voice.clearError } }} />}
      {liveVoice.error && <Notice notice={{ message: liveVoice.error, action: { label: "Dismiss live voice notice", run: liveVoice.clearError } }} />}
      {voice.notice && <p className="voice-status muted" role="status">{voice.notice}</p>}
      {liveVoice.notice && <p className="voice-status muted" role="status">{liveVoice.notice}</p>}
    </div>}
    {composerAccessory}
    {closed ? <div className="composer-closed"><p className="muted">{closed}</p>{turns.running && <Button variant="outline" onClick={() => void turns.stop()}>Stop reply</Button>}</div> : <div className="composer-area">
      {recording.error && <Notice notice={{ message: recording.error, action: { label: "Dismiss recording notice", run: recording.clearError } }} />}
      {speech.error && <Notice notice={{ message: speech.error, action: { label: "Dismiss dictation notice", run: speech.clearError } }} />}
      {turns.notice && <Notice notice={{ message: turns.notice.message, action: turns.notice.reconnect ? { label: "Reconnect", run: turns.notice.reconnect } : turns.notice.recovery ? { label: "Check reply recovery", run: () => void turns.recover() } : turns.notice.pending ? { label: "Retry unconfirmed message", run: () => void retryPending() } : undefined }}>
        {turns.notice.settingsLink && <> <Link to={turns.notice.settingsLink.to}>{turns.notice.settingsLink.label}</Link>.</>}
      </Notice>}
      {liveVoice.live ? <LivePanel live={liveVoice} interview={interview} interruptBySpeaking={voice.data?.settings.live_interrupt !== false}
        text={liveDraft.value} onTextChange={liveDraft.setValue} onAccepted={(text) => { if (liveDraftRef.current.value === text) liveDraftRef.current.clear(); }} />
      : <form className="composer" noValidate onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <div className={`composer-input${tooLong ? " is-invalid" : ""}`}>
          <label htmlFor={`message-${thread.id}`} className="sr-only">Message</label>
          <textarea id={`message-${thread.id}`} ref={input} rows={1} value={draft} disabled={!!sendLocked} placeholder={interview ? "Answer the interviewer…" : `Message your ${ROLE_LABELS[fixedRole ?? role].toLowerCase()}…`}
            onChange={(event) => setDraft(event.target.value)} onKeyDown={onKeyDown} aria-invalid={tooLong || undefined} aria-describedby={`message-help-${thread.id}`}
            />
          {recording.supported ? <Button className={`icon-button${recording.active ? " is-recording" : ""}`} aria-pressed={recording.active} aria-label={recording.status === "recording" ? "Finish recording" : recording.active ? "Cancel voice input" : "Record a voice draft"} disabled={busy || !active} onClick={() => { claimMicrophone(); voice.stop(); void recording.toggle(); }}><Icon name="mic" /></Button>
            : speech.supported && <Button type="button" className={`icon-button${speech.active ? " is-recording" : ""}`} aria-pressed={speech.active} aria-label={speech.active ? "Stop dictation" : "Dictate"} disabled={busy || !active} onClick={() => { claimMicrophone(); voice.stop(); speech.toggle(); }}>
            <Icon name="mic" />
          </Button>}
          {liveAvailable && <Button type="button" className="icon-button live-button" aria-label="Start live voice" title="Live voice: talk hands-free" disabled={busy || !active || turns.items === null} onClick={startLive}><Icon name="live" /></Button>}
          {turns.running
            ? <Button type="button" variant="outline" className="stop-button" onClick={() => void turns.stop()}><Icon name="stop" size={18} />Stop</Button>
            : <Button type="submit" variant="primary" className="send-button" aria-label={turns.sending ? "Sending message" : "Send"} busy={turns.sending} busyContent="replace" disabled={!draft.trim() || tooLong || busy || turns.items === null || turns.loadError !== null}><Icon name="send" /></Button>}
        </div>
      </form>}
      {!liveVoice.live && liveDraft.value && <p className="muted" role="status">Unsent live text is kept. <Button onClick={() => {
        setDraft(previous => previous ? `${previous.trimEnd()}\n${liveDraft.value}` : liveDraft.value); liveDraft.clear();
      }}>Add live text to message draft</Button></p>}
      <div className="composer-footer">
      {!liveVoice.live && <>
        <p id={`message-help-${thread.id}`} className="composer-help">
          {sendLocked ? <span role="status">{sendLocked}</span> : tooLong ? <span className="field-error">Use {MAX_MESSAGE.toLocaleString()} characters or fewer.</span>
            : <span>Enter to send · Shift+Enter for a new line{providerMode === "demo" ? " · Demo replies" : ""}</span>}
        </p>
      </>}
      <div className="conversation-voice"><span>{voice.loading ? "Checking voice…" : !voice.data?.settings.enabled ? "Read-aloud off" : liveAvailable ? "Local voice · Live voice ready" : voice.data.server.configured && voice.data.server.reachable ? "Local voice" : "Browser read-aloud"}</span><Link to="/settings#settings-voice" hidden={focused}>Voice settings</Link>
        {!voice.data && !voice.loading && <Button onClick={() => void voice.reload()}>Retry voice</Button>}
      </div>
      </div>
      {recording.active && <p className="voice-status muted" role="status">{recording.status === "starting" ? "Opening microphone…" : recording.status === "recording" ? "Recording… Finish recording to add words to your draft." : "Transcribing… Your message will stay in the draft for review."}</p>}
      {speech.active && <p className="dictation-status" role="status">{speech.status === "starting" ? "Starting dictation…" : speech.status === "stopping" ? "Finishing dictation…" : "Listening… Speech is added to your draft. Review it before sending."}</p>}
      {stored.status === "unavailable" && draft && <p className="muted composer-draft-warning" role="status">This browser could not store your draft. Keep this conversation open until you send it.</p>}
    </div>}
  </div>;
}

const STATE_LABEL: Partial<Record<ChatItem["state"], string>> = {
  partial: "Incomplete reply",
  stopped: "Stopped",
  failed: "Reply failed",
};
const LIMIT_LABELS: Record<string, string> = { rounds: "step limit", tool_calls: "tool limit", time: "time limit", budget: "spending limit", length: "reply length limit" };

/** Actions proposed in this thread's replies, by the message that proposed them. */
function useProposedActions(workspaceId: string, items: ChatItem[] | null) {
  const [actions, setActions] = useState<Action[]>([]);
  const finished = items?.filter((i) => i.messageId && i.role === "assistant").length ?? 0;
  useEffect(() => {
    if (!finished) return;
    let live = true;
    listActions(workspaceId).then((found) => { if (live) setActions(found.filter((a) => a.origin_message_id)); }, () => undefined);
    return () => { live = false; };
  }, [workspaceId, finished]);
  const byMessage = useMemo(() => {
    const map = new Map<string, Action[]>();
    for (const action of actions) map.set(action.origin_message_id!, [...(map.get(action.origin_message_id!) ?? []), action]);
    return map;
  }, [actions]);
  const update = (next: Action) => setActions((previous) => previous.map((a) => (a.id === next.id ? next : a)));
  return { byMessage, update };
}

function MessageItem({ item, actions, onAction, voice, onRead, activityVisible, outcomesVisible, recoveryBlocked, onRecover }: { item: ChatItem; actions?: Action[]; onAction: (action: Action) => void; voice: ReplySpeech; onRead: () => void; activityVisible?: (activity: ToolActivity) => boolean; outcomesVisible: boolean; recoveryBlocked: boolean; onRecover: () => void }) {
  if (item.role === "user") {
    const code = item.text.match(/^Submitted code\n\n(`{3,})\w+\n([\s\S]*)\n\1$/);
    return <article className="message message-user" aria-label="You">
      {code ? <details><summary>Submitted code</summary><pre className="dsa-submission-code"><code>{code[2]}</code></pre></details> : <p className="message-text">{item.text}</p>}
    </article>;
  }
  const label = item.answeredAs ? ROLE_LABELS[item.answeredAs] : "Assistant";
  const activities = activityVisible ? item.activities.filter(activityVisible) : item.activities;
  return <article className="message message-assistant" aria-label={label} aria-busy={item.state === "streaming" || undefined}>
    <span className="message-role">{label}</span>
    {activities.length > 0 && <ul className="activity" aria-label="Activity">
      {activities.map((activity) => <li key={activity.call_id} className={`activity-${activity.state}`}>
        {activity.state === "running" && <span className="button-spinner" aria-hidden="true" />}
        {activity.state === "done" && <Icon name="check" size={16} />}
        {activity.state === "failed" && <Icon name="close" size={16} />}
        <span>{activity.summary}</span>
      </li>)}
    </ul>}
    {item.text ? <ReplyContent text={item.text} streaming={item.state === "streaming"} />
      : item.state === "streaming" && <p className="typing" aria-label="Writing"><span /><span /><span /></p>}
    {item.error && <p className="message-error">{item.error}</p>}
    {!!item.outcomes?.length && outcomesVisible && !activityVisible && <ul className="activity" aria-label="Confirmed changes">{item.outcomes.map((outcome, i) => <li key={i}>{outcome}</li>)}</ul>}
    {item.limitedBy && <p className="message-meta">Stopped early: {LIMIT_LABELS[item.limitedBy] ?? "a reply limit"}. Review this reply before asking to continue.</p>}
    {STATE_LABEL[item.state] && <p className="message-meta">{STATE_LABEL[item.state]}</p>}
    {item.recovery && <div className="reply-recovery">
      {item.errorCode && (item.errorCode.startsWith("budget_") || item.errorCode === "unpriced") && <Link to="/settings#settings-spending">Review spending</Link>}
      <Button type="button" variant="outline" disabled={recoveryBlocked} onClick={onRecover}>{item.recovery.mode === "continue" ? "Continue reply" : "Retry reply"}</Button></div>}
    {!!item.sources?.length && item.state !== "streaming" && <div className="reply-sources" aria-label="Sources">
      <span className="reply-sources-label">From</span>
      <ul>{item.sources.map((source) => <li key={source.n}><span className="reply-source-n" aria-hidden="true">{source.n}</span><MaterialRefLink value={source} /></li>)}</ul>
    </div>}
    {item.text && <ReplyTools item={item} voice={voice} onRead={onRead} />}
    {!!actions?.length && <div className="action-cards">{actions.map((action) => <ActionCard key={action.id} action={action} onChange={onAction} />)}</div>}
  </article>;
}

function ReplyTools({ item, voice, onRead }: { item: ChatItem; voice: ReplySpeech; onRead: () => void }) {
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const copy = async () => {
    setBusy(true); setStatus("");
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(item.text);
      setStatus("Reply copied.");
    } catch { setStatus("Copy is unavailable here. Select the reply text and copy it."); }
    finally { setBusy(false); }
  };
  return <div className="reply-tools">
    {item.cost && <span className="reply-cost"><span className="sr-only">Reply cost: </span>{turnCostLabel(item.cost)}</span>}
    <Button type="button" busy={busy} onClick={() => void copy()}>Copy reply</Button>
    {voice.data?.settings.enabled && (voice.reading?.key === item.key
      ? <>
        <Button onClick={voice.reading.phase === "paused" ? voice.resume : voice.pause}>{voice.reading.phase === "paused" ? "Resume read-aloud" : "Pause read-aloud"}</Button>
        <Button onClick={voice.stop}>Stop read-aloud</Button>
        <label className="reply-speed">Speed <select aria-label="Read-aloud speed" disabled={voice.speedPending} value={voice.data.settings.speed} onChange={event => void voice.setSpeed(Number(event.target.value))}>
          {![.5, .75, 1, 1.25, 1.5, 1.75, 2].includes(voice.data.settings.speed) && <option value={voice.data.settings.speed}>{voice.data.settings.speed}×</option>}
          {[.5, .75, 1, 1.25, 1.5, 1.75, 2].map(speed => <option key={speed} value={speed}>{speed}×</option>)}
        </select></label>
      </>
      : <Button onClick={() => { onRead(); voice.play(item.key, item.text, item.state !== "streaming"); }}>Read aloud</Button>)}
    {voice.reading?.key === item.key && <span className="reply-copy-status" role="status">{{ loading: "Preparing audio…", playing: "Reading aloud…", paused: "Reading paused", waiting: "Waiting for more text…" }[voice.reading.phase]}</span>}
    <span className="reply-copy-status" role="status">{status}</span>
  </div>;
}
