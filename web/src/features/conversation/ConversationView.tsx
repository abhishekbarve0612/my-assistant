import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { listActions } from "../../api/client";
import type { Action, Health, Thread, ThreadRole } from "../../api/contracts";
import { ActionCard } from "./ActionCard";
import { FocusPanel } from "./FocusPanel";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { useSpeechInput } from "./useSpeechInput";
import { useTurns, type ChatItem } from "./useTurns";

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
export function ConversationView({ thread, providerMode, closed, onThreadsChanged }: {
  thread: Thread; providerMode: Health["provider_mode"]; closed?: string; onThreadsChanged?: () => void;
}) {
  const turns = useTurns(thread.id);
  const [role, setRole] = useState<ThreadRole>(thread.role);
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const speech = useSpeechInput((text) => setDraft((previous) => (previous ? `${previous.trimEnd()} ${text}` : text)));
  const tooLong = Array.from(draft).length > MAX_MESSAGE;
  const proposed = useProposedActions(thread.workspace_id, turns.items);
  const finished = turns.items?.filter((i) => i.messageId && i.role === "assistant").length ?? 0;

  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns.items]);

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
    const sent = draft;
    if (await turns.send(sent, role)) setDraft((current) => (current === sent ? "" : current));
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  };

  const busy = turns.sending || turns.running !== null;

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

    <div className="messages" role="log" aria-label="Conversation" aria-live="off">
      {turns.items === null && !turns.loadError && <Loading label="Loading the conversation…" />}
      {turns.loadError && <Notice notice={{ message: turns.loadError, action: { label: "Retry", run: () => void turns.reload() } }} />}
      {turns.items?.length === 0 && <EmptyState title="Ask anything about this subject">
        Short answers by default; ask for more depth, an example, or a hint instead of the answer.
      </EmptyState>}
      {turns.items?.map((item) => <MessageItem key={item.key} item={item}
        actions={item.messageId ? proposed.byMessage.get(item.messageId) : undefined} onAction={proposed.update} />)}
      <div ref={end} />
    </div>
    <p className="sr-only" aria-live="polite">{turns.announcement}</p>

    {closed ? <p className="muted composer-closed">{closed}</p> : <div className="composer-area">
      {turns.notice && <Notice notice={{ message: turns.notice.message, action: turns.notice.reconnect ? { label: "Reconnect", run: turns.notice.reconnect } : undefined }}>
        {turns.notice.paused && <> <Link to="/settings">Open Settings</Link>.</>}
      </Notice>}
      <form className="composer" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <div className={`composer-input${tooLong ? " is-invalid" : ""}`}>
          <label htmlFor={`message-${thread.id}`} className="sr-only">Message</label>
          <textarea id={`message-${thread.id}`} ref={input} rows={1} value={draft} placeholder={interview ? "Answer the interviewer…" : `Message your ${ROLE_LABELS[role].toLowerCase()}…`}
            onChange={(event) => setDraft(event.target.value)} onKeyDown={onKeyDown} aria-invalid={tooLong || undefined}
            style={{ height: "auto" }} onInput={(event) => { const el = event.currentTarget; el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 160)}px`; }} />
          {speech.supported && <Button type="button" className="icon-button" aria-pressed={speech.listening} aria-label={speech.listening ? "Stop dictation" : "Dictate"} onClick={speech.toggle}>
            <Icon name="mic" />
          </Button>}
          {turns.running
            ? <Button type="button" variant="outline" className="stop-button" onClick={() => void turns.stop()}><Icon name="stop" size={18} />Stop</Button>
            : <Button type="submit" variant="primary" className="send-button" aria-label="Send" busy={turns.sending} disabled={!draft.trim() || tooLong || busy}><Icon name="send" /></Button>}
        </div>
        <p className="composer-help">
          {tooLong ? <span className="field-error">Keep messages under {MAX_MESSAGE.toLocaleString()} characters.</span>
            : <span>Enter to send · Shift+Enter for a new line{providerMode === "demo" ? " · Demo replies" : ""}</span>}
        </p>
      </form>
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
  const label = item.answeredAs ? ROLES.find((r) => r.id === item.answeredAs)?.label : "Assistant";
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
    {item.text ? <p className="message-text">{item.text}</p>
      : item.state === "streaming" && <p className="typing" aria-label="Writing"><span /><span /><span /></p>}
    {item.error && <p className="message-error">{item.error}</p>}
    {STATE_LABEL[item.state] && <p className="message-meta">{STATE_LABEL[item.state]}</p>}
    {!!actions?.length && <div className="action-cards">{actions.map((action) => <ActionCard key={action.id} action={action} onChange={onAction} />)}</div>}
  </article>;
}
