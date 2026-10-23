import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { listActions } from "../../api/client";
import type { Action, Health, Thread, ThreadRole } from "../../api/contracts";
import { ActionCard } from "./ActionCard";
import { FocusPanel } from "./FocusPanel";
import { ReplyContent } from "./ReplyContent";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { useSpeechInput } from "./useSpeechInput";
import { useTurns, type ChatItem } from "./useTurns";
import { useStoredDraft } from "../../drafts";
import { turnCostLabel } from "../../spending/format";
import "./conversation-experience.css";

export const ROLES: { id: ThreadRole; label: string; description: string }[] = [
  { id: "tutor", label: "Tutor", description: "Explains and checks understanding." },
  { id: "coach", label: "Coach", description: "Plans realistic next actions." },
  { id: "mentor", label: "Mentor", description: "Routine, habits, and how you're doing." },
  { id: "thinking_partner", label: "Thinking partner", description: "Helps you think a decision through; you decide." },
];

/** Labels for every role, including the interviewer, which only interview threads use. */
export const ROLE_LABELS: Record<ThreadRole, string> = {
  tutor: "Tutor", coach: "Coach", mentor: "Mentor", interviewer: "Interviewer", thinking_partner: "Thinking partner",
};

const MAX_MESSAGE = 8000;

/**
 * One thread's conversation. The role can change at any time; it applies from the next message
 * and never clears the history. With `closed`, the history is read-only and that text says why.
 */
export function ConversationView({ thread, providerMode, closed, active = true, onThreadsChanged }: {
  thread: Thread; providerMode: Health["provider_mode"]; closed?: string; active?: boolean; onThreadsChanged?: () => void;
}) {
  const turns = useTurns(thread.id);
  const [role, setRole] = useState<ThreadRole>(thread.role);
  const stored = useStoredDraft(`conversation:${thread.id}`, "", (value): value is string => typeof value === "string");
  const { value: draft, setValue: setDraft } = stored;
  const storedRef = useRef(stored);
  storedRef.current = stored;
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const [atLatest, setAtLatest] = useState(true);
  const speech = useSpeechInput((text) => setDraft((previous) => (previous ? `${previous.trimEnd()} ${text}` : text)));
  const tooLong = Array.from(draft).length > MAX_MESSAGE;
  const proposed = useProposedActions(thread.workspace_id, turns.items);
  const finished = turns.items?.filter((i) => i.messageId && i.role === "assistant").length ?? 0;

  useLayoutEffect(() => {
    const textarea = input.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
  }, [draft]);

  useEffect(() => { if (active && following.current) end.current?.scrollIntoView({ block: "end" }); }, [active, turns.items]);
  useEffect(() => { if (!active || closed || turns.sending || turns.running) speech.cancel(); }, [active, closed, turns.sending, turns.running, speech.cancel]);

  // After a refresh, keep answering in the role the conversation last used.
  const restored = useRef(false);
  useEffect(() => {
    if (restored.current || !turns.items) return;
    restored.current = true;
    const last = [...turns.items].reverse().find((item) => item.role === "assistant" && item.answeredAs);
    // An interview thread answers only as the interviewer, and nothing else does.
    if (last?.answeredAs && last.answeredAs !== "interviewer" && thread.role !== "interviewer") setRole(last.answeredAs);
  }, [turns.items, thread.role]);
  const interview = thread.role === "interviewer";

  const submit = async () => {
    if (!draft.trim() || tooLong) return;
    speech.cancel();
    following.current = true; setAtLatest(true);
    const sent = draft;
    if (await turns.send(sent, role) && storedRef.current.value === sent) storedRef.current.clear();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {
      event.preventDefault();
      void submit();
    }
  };

  const busy = turns.sending || turns.running !== null;
  const retryPending = async () => {
    speech.cancel();
    const pending = turns.notice?.pending;
    if (pending && await turns.send(pending.text, pending.role) && storedRef.current.value.trim() === pending.text) storedRef.current.clear();
  };

  return <div className="conversation">
    <div className="conversation-bar">
      <h2 className="conversation-title">{thread.title}</h2>
      {!interview && <fieldset className="segmented" aria-describedby={`role-help-${thread.id}`}>
        <legend className="sr-only">Reply as</legend>
        {ROLES.map((option) => <label key={option.id} className={option.id === role ? "is-selected" : ""} title={option.description}>
          <input type="radio" name={`role-${thread.id}`} value={option.id} checked={option.id === role} onChange={() => setRole(option.id)} />
          <span>{option.label}</span>
        </label>)}
      </fieldset>}
      <p id={`role-help-${thread.id}`} className="sr-only">Changes who answers your next message. Earlier messages stay.</p>
      {!interview && role === "thinking_partner" && <p className="role-description">Think through options and trade-offs. The choice stays yours.</p>}
    </div>

    {!interview && !closed && <FocusPanel workspaceId={thread.workspace_id} threadId={thread.id} refreshKey={finished} onThreadsChanged={onThreadsChanged} />}

    <div className="messages" role="log" aria-label="Conversation" aria-live="off" onScroll={(event) => {
      const log = event.currentTarget;
      const latest = log.scrollHeight - log.scrollTop - log.clientHeight <= 64;
      following.current = latest; setAtLatest(latest);
    }}>
      {turns.items === null && !turns.loadError && <Loading label="Loading the conversation…" />}
      {turns.loadError && <Notice notice={{ message: turns.loadError, action: { label: "Retry", run: () => void turns.reload() } }} />}
      {turns.items?.length === 0 && <EmptyState title="Ask anything about this subject">
        Short answers by default; ask for more depth, an example, or a hint instead of the answer.
      </EmptyState>}
      {turns.items?.map((item) => <MessageItem key={item.key} item={item}
        actions={item.messageId ? proposed.byMessage.get(item.messageId) : undefined} onAction={proposed.update} />)}
      <div ref={end} />
    </div>
    {!atLatest && <div className="latest-messages"><Button type="button" variant="outline" onClick={() => {
      following.current = true; setAtLatest(true); end.current?.scrollIntoView({ block: "end" });
    }}>Jump to latest</Button></div>}
    <p className="sr-only" aria-live="polite">{turns.announcement}</p>

    {closed ? <p className="muted composer-closed">{closed}</p> : <div className="composer-area">
      {speech.error && <Notice notice={{ message: speech.error, action: { label: "Dismiss dictation notice", run: speech.clearError } }} />}
      {turns.notice && <Notice notice={{ message: turns.notice.message, action: turns.notice.reconnect ? { label: "Reconnect", run: turns.notice.reconnect } : turns.notice.pending ? { label: "Retry unconfirmed message", run: () => void retryPending() } : undefined }}>
        {turns.notice.settingsLink && <> <Link to={turns.notice.settingsLink.to}>{turns.notice.settingsLink.label}</Link>.</>}
      </Notice>}
      <form className="composer" noValidate onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <div className={`composer-input${tooLong ? " is-invalid" : ""}`}>
          <label htmlFor={`message-${thread.id}`} className="sr-only">Message</label>
          <textarea id={`message-${thread.id}`} ref={input} rows={1} value={draft} placeholder={interview ? "Answer the interviewer…" : `Message your ${ROLE_LABELS[role].toLowerCase()}…`}
            onChange={(event) => setDraft(event.target.value)} onKeyDown={onKeyDown} aria-invalid={tooLong || undefined} aria-describedby={`message-help-${thread.id}`}
            />
          {speech.supported && <Button type="button" className={`icon-button${speech.active ? " is-recording" : ""}`} aria-pressed={speech.active} aria-label={speech.active ? "Stop dictation" : "Dictate"} disabled={busy || !active} onClick={speech.toggle}>
            <Icon name="mic" />
          </Button>}
          {turns.running
            ? <Button type="button" variant="outline" className="stop-button" onClick={() => void turns.stop()}><Icon name="stop" size={18} />Stop</Button>
            : <Button type="submit" variant="primary" className="send-button" aria-label="Send" busy={turns.sending} disabled={!draft.trim() || tooLong || busy || turns.items === null || turns.loadError !== null}><Icon name="send" /></Button>}
        </div>
        <p id={`message-help-${thread.id}`} className="composer-help">
          {tooLong ? <span className="field-error">Use {MAX_MESSAGE.toLocaleString()} characters or fewer.</span>
            : <span>Enter to send · Shift+Enter for a new line{providerMode === "demo" ? " · Demo replies" : ""}</span>}
        </p>
      </form>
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

function MessageItem({ item, actions, onAction }: { item: ChatItem; actions?: Action[]; onAction: (action: Action) => void }) {
  if (item.role === "user") {
    return <article className="message message-user" aria-label="You">
      <p className="message-text">{item.text}</p>
    </article>;
  }
  const label = item.answeredAs ? ROLE_LABELS[item.answeredAs] : "Assistant";
  return <article className="message message-assistant" aria-label={label} aria-busy={item.state === "streaming" || undefined}>
    <span className="message-role">{label}</span>
    {item.activities.length > 0 && <ul className="activity" aria-label="Activity">
      {item.activities.map((activity) => <li key={activity.call_id} className={`activity-${activity.state}`}>
        {activity.state === "running" && <span className="button-spinner" aria-hidden="true" />}
        {activity.state === "done" && <Icon name="check" size={16} />}
        {activity.state === "failed" && <Icon name="close" size={16} />}
        <span>{activity.summary}</span>
      </li>)}
    </ul>}
    {item.text ? <ReplyContent text={item.text} streaming={item.state === "streaming"} />
      : item.state === "streaming" && <p className="typing" aria-label="Writing"><span /><span /><span /></p>}
    {item.error && <p className="message-error">{item.error}</p>}
    {STATE_LABEL[item.state] && <p className="message-meta">{STATE_LABEL[item.state]}</p>}
    {item.state !== "streaming" && item.text && <ReplyTools item={item} />}
    {!!actions?.length && <div className="action-cards">{actions.map((action) => <ActionCard key={action.id} action={action} onChange={onAction} />)}</div>}
  </article>;
}

function ReplyTools({ item }: { item: ChatItem }) {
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
    <span className="reply-copy-status" role="status">{status}</span>
  </div>;
}
