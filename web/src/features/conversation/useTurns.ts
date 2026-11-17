import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createTurn, getMessages, newRequestId, recoverTurn, stopTurn } from "../../api/client";
import type { CitedSource, Message, ThreadRole, ToolActivity, TurnCreated, TurnCost, TurnEvent } from "../../api/contracts";
import { streamTurnEvents } from "../../api/stream";
import { readDraft, removeDraft, writeDraft } from "../../drafts";
import { recordsChanged } from "../../api/memoryProposals";

interface PendingSend { text: string; role: ThreadRole; requestId: string; rehearsalRevision?: number; spoken?: boolean; spokenSeconds?: number; recoveredDraft?: { before: string; after: string } }
interface PendingRecovery { turnId: string; mode: "retry" | "continue"; requestId: string }
const isPendingRecovery = (value: unknown): value is PendingRecovery => {
  if (!value || typeof value !== "object") return false;
  const item = value as Record<string, unknown>;
  return typeof item.turnId === "string" && typeof item.requestId === "string" && (item.mode === "retry" || item.mode === "continue");
};
const recoveryNotice = (recovery: PendingRecovery): TurnNotice => ({ message: "Couldn't confirm the reply recovery. Check the saved request before trying again. Your draft is kept.", recovery });
const isPendingSend = (value: unknown): value is PendingSend => {
  if (!value || typeof value !== "object") return false;
  const pending = value as Record<string, unknown>;
  const recovery = pending.recoveredDraft as Record<string, unknown> | undefined;
  return (recovery === undefined || !!recovery && typeof recovery === "object" && typeof recovery.before === "string" && typeof recovery.after === "string") && typeof pending.text === "string" && typeof pending.requestId === "string" &&
    ["study", "tutor", "dsa_tutor", "coach", "mentor", "thinking_partner", "interviewer"].includes(String(pending.role)) &&
    (pending.spoken === undefined || typeof pending.spoken === "boolean") &&
    (pending.spokenSeconds === undefined || typeof pending.spokenSeconds === "number" && Number.isFinite(pending.spokenSeconds) && pending.spokenSeconds >= 0) &&
    (pending.rehearsalRevision === undefined || typeof pending.rehearsalRevision === "number" && Number.isInteger(pending.rehearsalRevision) && pending.rehearsalRevision >= 0);
};

export type ItemState = "complete" | "partial" | "streaming" | "stopped" | "failed";

export interface ChatItem {
  key: string;
  /** The stored message, once there is one. */
  messageId: string | null;
  turnId?: string | null;
  recovery?: Message["recovery"];
  errorCode?: string | null;
  ordinal?: number | null;
  role: "user" | "assistant";
  text: string;
  state: ItemState;
  answeredAs: ThreadRole | null;
  activities: ToolActivity[];
  outcomes?: string[];
  sources?: CitedSource[];
  limitedBy?: string | null;
  error: string | null;
  cost: TurnCost | null;
  createdAt: string | null;
}

export interface TurnNotice {
  message: string;
  /** Replies can't be sent right now (budget or provider), but the rest of the app still works. */
  paused?: boolean;
  settingsLink?: { to: string; label: string };
  reconnect?: () => void;
  pending?: PendingSend;
  recovery?: PendingRecovery;
}

const pendingNotice = (pending: PendingSend): TurnNotice => ({
  message: "Couldn't confirm your message was sent. Your draft is kept; retry the unconfirmed message to check it without sending a duplicate.", pending,
});

const RECONNECT_DELAYS_MS = [0, 600, 2000];
const PAUSED_CODES = new Set(["budget_exceeded", "budget_not_configured", "budget_blocked", "unpriced", "provider_unavailable", "model_not_configured"]);

export const fromMessage = (message: Message): ChatItem => ({
  key: message.id,
  messageId: message.id,
  turnId: message.turn_id,
  recovery: message.recovery,
  errorCode: message.error?.code,
  ordinal: message.ordinal ?? null,
  role: message.role,
  text: message.text,
  state: message.turn_state === "failed" ? "failed" : message.turn_state === "stopped" ? "stopped" : message.state,
  answeredAs: message.answered_as ?? null,
  activities: [],
  outcomes: message.actions ?? [],
  sources: message.sources ?? [],
  limitedBy: message.limited_by ?? null,
  error: message.error?.message ?? null,
  cost: null,
  createdAt: message.created_at,
});

const replyItem = (turnId: string, role: ThreadRole | null): ChatItem => ({
  key: `reply-${turnId}`, turnId, messageId: null, role: "assistant", text: "", state: "streaming", answeredAs: role, activities: [], error: null, cost: null, createdAt: null,
});

/** Applies one turn event to the reply it belongs to. Terminal events carry the saved text. */
export function applyEvent(item: ChatItem, event: TurnEvent): ChatItem {
  switch (event.type) {
    case "text_delta":
      return { ...item, text: item.text + event.payload.text };
    case "tool_activity": {
      const others = item.activities.filter((a) => a.call_id !== event.payload.call_id);
      return { ...item, activities: [...others, event.payload] };
    }
    case "completed":
      return { ...item, state: "complete", messageId: event.payload.message_id, text: event.payload.text ?? item.text, cost: event.payload.cost ?? null, limitedBy: event.payload.limited_by ?? null, outcomes: event.payload.actions ?? item.outcomes };
    case "stopped":
      return { ...item, state: "stopped", messageId: event.payload.message_id, text: event.payload.text || item.text, cost: event.payload.cost ?? null };
    case "error":
      return { ...item, state: "failed", text: event.payload.text || item.text, error: event.payload.message, cost: event.payload.cost ?? null };
    default:
      return item;
  }
}

/**
 * Owns one thread's messages and its running turn: send, stream, stop, and reconnect.
 *
 * A send that fails keeps the draft and is never resent automatically. A dropped reply
 * connection reconnects from the last event sequence it saw, so the message is never reposted
 * and the provider is never called again.
 */
export function useTurns(threadId: string, rehearsalRevision?: number) {
  const pendingKey = `conversation-send:${threadId}`;
  const recoveryKey = `conversation-recovery:${threadId}`;
  const uncertainRecovery = useMemo(() => ({ current: readDraft(recoveryKey, isPendingRecovery) }), [recoveryKey]);
  const uncertain = useMemo(() => ({ current: readDraft(pendingKey, isPendingSend) }), [pendingKey]);
  const [items, setItems] = useState<ChatItem[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [suggest, setSuggest] = useState<TurnCreated["suggest"] | null>(null);
  const [notice, setNotice] = useState<TurnNotice | null>(() => uncertainRecovery.current ? recoveryNotice(uncertainRecovery.current) : uncertain.current ? pendingNotice(uncertain.current) : null);
  const [announcement, setAnnouncement] = useState("");
  const controller = useRef<AbortController | null>(null);
  const lastSeq = useRef(0);
  const sendingLock = useRef(false);
  const runningRef = useRef<string | null>(null);
  const terminalWaiters = useRef(new Set<(confirmed: boolean) => void>());
  const finishWaiters = (confirmed: boolean) => {
    for (const done of terminalWaiters.current) done(confirmed);
    terminalWaiters.current.clear();
  };
  const loadGeneration = useRef(0);
  const mounted = useRef(true);

  const updateReply = useCallback((turnId: string, update: (item: ChatItem) => ChatItem) => {
    setItems((previous) => {
      const next = previous?.map((item) => item.key === `reply-${turnId}` ? update(item) : item);
      const reply = next?.find((item) => item.key === `reply-${turnId}`);
      return reply?.messageId ? next!.filter((item) => item.key === reply.key || item.messageId !== reply.messageId) : next ?? previous;
    });
  }, []);

  const follow = useCallback(async (turnId: string) => {
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    runningRef.current = turnId; setRunning(turnId);
    setNotice(uncertainRecovery.current ? recoveryNotice(uncertainRecovery.current) : null);
    for (let attempt = 0; attempt <= RECONNECT_DELAYS_MS.length; attempt++) {
      try {
        for await (const event of streamTurnEvents(turnId, lastSeq.current, abort.signal)) {
          if (event.seq <= lastSeq.current) continue;
          lastSeq.current = event.seq;
          attempt = 0;
          updateReply(turnId, (item) => applyEvent(item, event));
          if (event.type === "completed" || event.type === "stopped" || event.type === "error") {
            runningRef.current = null; setRunning(null); finishWaiters(true);
            setAnnouncement(event.type === "completed" ? "Reply finished." : event.type === "stopped" ? "Reply stopped." : "The reply failed.");
            recordsChanged();
            // Persisted action summaries are written before the terminal event. Reconcile
            // metadata only, so a late history read cannot replace newer streamed text.
            void getMessages(threadId).then((page) => {
              if (!mounted.current || abort.signal.aborted) return;
              const saved = new Map(page.items.map((m) => [m.id, m]));
              setItems((previous) => previous?.map((item) => {
                const message = (item.messageId ? saved.get(item.messageId) : undefined) ?? page.items.find(message => message.turn_id === item.turnId && message.role === item.role);
                return message ? { ...item, messageId: message.id, recovery: message.recovery, errorCode: message.error?.code, error: message.error?.message ?? item.error, outcomes: message.actions ?? item.outcomes, sources: message.sources ?? item.sources, ordinal: message.ordinal ?? item.ordinal } : item;
              }) ?? null);
            }).catch(() => { /* Saved summaries remain available on explicit history reload. */ });
            return;
          }
        }
        return;
      } catch (error) {
        if (abort.signal.aborted || !mounted.current) return;
        // A refused connection surfaces as a TypeError from fetch; treat it like a dropped stream.
        const ended = !(error instanceof ApiError) || error.code === "stream_ended";
        if (!ended || attempt === RECONNECT_DELAYS_MS.length) {
          setNotice({
            message: "The reply connection dropped. What arrived so far is kept; reconnect to see the rest.",
            reconnect: () => { void follow(turnId); },
          });
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, RECONNECT_DELAYS_MS[attempt]));
        if (abort.signal.aborted) return;
      }
    }
  }, [updateReply, threadId, uncertainRecovery]);

  const load = useCallback(async () => {
    const token = ++loadGeneration.current;
    setLoadError(null);
    try {
      const page = await getMessages(threadId);
      if (!mounted.current || token !== loadGeneration.current) return;
      const loaded = page.items.map(fromMessage);
      if (page.running_turn) {
        const turnId = page.running_turn.turn_id;
        // Replay the running turn from its first event; its reply isn't saved as a message yet.
        lastSeq.current = 0;
        setItems([...loaded.filter((item) => !(item.role === "assistant" && item.key === `reply-${turnId}`)), replyItem(turnId, null)]);
        void follow(turnId);
      } else {
        setItems(loaded);
      }
    } catch (error) {
      if (mounted.current && token === loadGeneration.current) setLoadError(error instanceof ApiError ? error.message : "Couldn't load this conversation.");
    }
  }, [threadId, follow]);

  useEffect(() => {
    mounted.current = true;
    void load();
    return () => { mounted.current = false; ++loadGeneration.current; controller.current?.abort(); finishWaiters(false); };
  }, [load]);

  /** Reconcile only persisted metadata; never replace a running reply or replay a turn. */
  const syncOrdinals = useCallback(async () => {
    try {
      const page = await getMessages(threadId);
      if (!mounted.current) return;
      const ordinals = new Map(page.items.map((m) => [m.id, m.ordinal]));
      setItems((previous) => previous?.map((item) => item.messageId && ordinals.has(item.messageId) ? { ...item, ordinal: ordinals.get(item.messageId) ?? null } : item) ?? null);
    } catch { /* A later explicit/session refresh can retry; history stays readable. */ }
  }, [threadId]);

  /** Returns true when the message was accepted, so the composer can clear its draft. */
  const send = useCallback(async (text: string, role: ThreadRole, spoken = false, spokenSeconds?: number): Promise<boolean> => {
    const message = text.trim();
    if (!message || sendingLock.current || runningRef.current || items === null || loadError) return false;
    const recovery = uncertainRecovery.current ?? readDraft(recoveryKey, isPendingRecovery);
    if (recovery) { setNotice(recoveryNotice(recovery)); return false; }
    const pending = uncertain.current ?? readDraft(pendingKey, isPendingSend);
    if (pending && (pending.text !== message || pending.role !== role)) {
      setNotice({ ...pendingNotice(pending), message: "An earlier message is still unconfirmed. Retry it before sending a different message. Your current draft is kept." });
      return false;
    }
    const requestId = pending?.requestId ?? newRequestId();
    const revision = pending ? pending.rehearsalRevision : rehearsalRevision;
    const attemptSpoken = pending ? pending.spoken ?? false : spoken;
    const attemptSeconds = pending ? pending.spokenSeconds : spokenSeconds;
    const attempt: PendingSend = { text: message, role, requestId, ...(pending?.recoveredDraft ? { recoveredDraft: pending.recoveredDraft } : {}), spoken: attemptSpoken, ...(attemptSeconds === undefined ? {} : { spokenSeconds: attemptSeconds }), ...(revision === undefined ? {} : { rehearsalRevision: revision }) };
    uncertain.current = attempt;
    writeDraft(pendingKey, attempt);
    const clearPending = () => {
      if (readDraft(pendingKey, isPendingSend)?.requestId === requestId) removeDraft(pendingKey);
      if (uncertain.current?.requestId === requestId) uncertain.current = null;
    };
    sendingLock.current = true;
    setSending(true); setNotice(null);
    try {
      const turn = await createTurn(threadId, message, role, requestId, attemptSpoken, attemptSeconds, revision);
      clearPending();
      if (!mounted.current) return true;
      setSuggest(turn.suggest ?? null);
      lastSeq.current = 0;
      setItems((previous) => [
        ...(previous ?? []).filter((item) => item.messageId !== turn.user_message.id && item.key !== `reply-${turn.turn_id}`),
        fromMessage(turn.user_message), replyItem(turn.turn_id, role),
      ]);
      void follow(turn.turn_id);
      return true;
    } catch (error) {
      const ambiguous = !(error instanceof ApiError) || error.code === "offline" || error.status >= 500 && !PAUSED_CODES.has(error.code);
      if (!ambiguous) clearPending();
      if (!mounted.current) return false;
      if (ambiguous) setNotice(pendingNotice(attempt));
      else if (PAUSED_CODES.has(error.code)) {
        const spending = error.code.startsWith("budget_");
        setNotice({
          paused: true,
          message: `${error.message} Replies are paused, but your library, notes, Today, and practice still work.`,
          settingsLink: spending
            ? { to: "/settings#settings-spending", label: "Review spending" }
            : { to: "/settings#settings-models", label: error.code === "model_not_configured" ? "Choose a model" : "Review models" },
        });
      } else if (error.code === "conflict") {
        setNotice({ message: "A reply is still being written in this thread. Wait for it, or stop it, then send again." });
      } else {
        setNotice({ message: error.message });
      }
      return false;
    } finally {
      sendingLock.current = false;
      if (mounted.current) setSending(false);
    }
  }, [threadId, follow, items, loadError, uncertain, pendingKey, rehearsalRevision, recoveryKey, uncertainRecovery]);

  const recover = useCallback(async (source?: Message["recovery"]): Promise<boolean> => {
    const pending = uncertainRecovery.current ?? readDraft(recoveryKey, isPendingRecovery);
    if (sendingLock.current || !pending && (runningRef.current || !source) || uncertain.current || items === null || loadError) return false;
    const attempt: PendingRecovery = pending ?? { turnId: source!.turn_id, mode: source!.mode, requestId: newRequestId() };
    uncertainRecovery.current = attempt;
    writeDraft(recoveryKey, attempt);
    sendingLock.current = true; setSending(true); setNotice(null);
    try {
      await recoverTurn(attempt.turnId, attempt.mode, attempt.requestId);
      // A receipt can refer to a completed attempt while another tab has already
      // started a newer turn. Follow the server's current turn, not that old receipt.
      const page = await getMessages(threadId);
      if (readDraft(recoveryKey, isPendingRecovery)?.requestId === attempt.requestId) removeDraft(recoveryKey);
      uncertainRecovery.current = null;
      if (!mounted.current) return true;
      setItems(previous => {
        const saved = page.items.map(message => {
          const old = previous?.find(item => item.messageId === message.id || item.turnId === message.turn_id && item.role === message.role);
          return { ...fromMessage(message), cost: old?.cost ?? null, activities: old?.activities ?? [] };
        });
        if (page.running_turn) saved.push(previous?.find(item => item.turnId === page.running_turn!.turn_id && item.role === "assistant") ?? replyItem(page.running_turn.turn_id, null));
        return saved;
      });
      if (page.running_turn) {
        if (runningRef.current !== page.running_turn.turn_id) { lastSeq.current = 0; void follow(page.running_turn.turn_id); }
      } else {
        controller.current?.abort(); runningRef.current = null; setRunning(null);
      }
      return true;
    } catch (error) {
      const ambiguous = !(error instanceof ApiError) || error.code === "offline" || error.status >= 500 && !PAUSED_CODES.has(error.code);
      if (!ambiguous) {
        if (readDraft(recoveryKey, isPendingRecovery)?.requestId === attempt.requestId) removeDraft(recoveryKey);
        uncertainRecovery.current = null;
      }
      if (mounted.current) {
        const spending = error instanceof ApiError && (error.code.startsWith("budget_") || error.code === "unpriced");
        setNotice(ambiguous ? recoveryNotice(attempt) : { message: error instanceof ApiError ? error.message : "Couldn't recover the reply.", ...(spending ? { settingsLink: { to: "/settings#settings-spending", label: "Review spending" } } : {}) });
      }
      return false;
    } finally {
      sendingLock.current = false;
      if (mounted.current) setSending(false);
    }
  }, [follow, items, loadError, recoveryKey, threadId, uncertain, uncertainRecovery]);

  // Microphone recovery appends to the ordinary draft; keep its exact before/after
  // snapshots with the pending identity so an explicit retry can undo only that append.
  const recordDraftRecovery = useCallback((text: string, before: string, after: string) => {
    const pending = uncertain.current;
    if (!pending || pending.text !== text.trim() || !pending.spoken) return;
    const recovered = { ...pending, recoveredDraft: { before, after } };
    uncertain.current = recovered;
    writeDraft(pendingKey, recovered);
    setNotice(previous => previous?.pending?.requestId === recovered.requestId ? { ...previous, pending: recovered } : previous);
  }, [uncertain, pendingKey]);

  // HTTP acknowledgement alone does not make a streamed turn terminal. A replacement
  // must observe its terminal event before another provider turn can be admitted.
  const stop = useCallback(async (): Promise<boolean> => {
    const turnId = runningRef.current;
    if (!turnId) return true;
    let complete!: (confirmed: boolean) => void;
    const terminal = new Promise<boolean>((resolve) => { complete = resolve; });
    terminalWaiters.current.add(complete);
    const timer = window.setTimeout(() => complete(false), 5000);
    try {
      await stopTurn(turnId);
      const confirmed = runningRef.current !== turnId || await terminal;
      if (!confirmed && mounted.current) setNotice({ message: "Couldn't confirm the reply stopped. Your next message is kept; reconnect or try again." });
      return confirmed && mounted.current;
    } catch (error) {
      if (mounted.current) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't confirm the reply stopped. It may still finish." });
      return false;
    } finally {
      window.clearTimeout(timer);
      terminalWaiters.current.delete(complete);
    }
  }, []);

  return { items, loadError, reload: load, syncOrdinals, running, sending, notice, suggest, clearSuggest: () => setSuggest(null), clearNotice: () => setNotice(null), announcement, send, recover, stop, recordDraftRecovery };
}
