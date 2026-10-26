import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, interviewAction, newRequestId } from "../../api/client";
import { getDsaThreadSession, reportDsaCase, retryDsaBrief, writeDsaSession, type DsaSession } from "../../api/dsa";
import { useStoredDraft } from "../../drafts";

type Action = "notes" | "code" | "step" | "end" | "recap" | "brief" | "case" | "pause" | "resume" | "hint" | "switch";
interface Pending { action: Action; body: Record<string, unknown>; after: number; caseId?: string }
const isPending = (v: unknown): v is Pending | null => v === null || !!v && typeof v === "object" && "action" in v && ["notes", "code", "step", "end", "recap", "brief", "case", "pause", "resume", "hint", "switch"].includes(String(v.action)) && "after" in v && typeof v.after === "number" && "body" in v && !!v.body && typeof v.body === "object" && !Array.isArray(v.body);

function recorded(s: DsaSession, p: Pending): boolean {
  const receiptRequired = ["notes", "code", "case"].includes(p.action) && typeof p.body.request_id === "string";
  const fresh = s.events.filter((e) => e.id > p.after && (!receiptRequired || e.data.request_id === p.body.request_id));
  switch (p.action) {
    case "notes": return fresh.some((e) => e.kind === "note" && e.detail === String(p.body.text).trim());
    case "code": return (!p.body.code || fresh.some((e) => e.kind === "code" && e.detail === String(p.body.code).trim())) && (!p.body.verdict || fresh.some((e) => e.kind === "verdict" && e.category === p.body.verdict && e.data.failing_input === (p.body.failing_input ?? "")));
    case "case": return fresh.some((e) => e.kind === "case_result" && e.category === p.caseId && e.detail === p.body.result && (e.data.actual ?? "") === (p.body.actual ?? ""));
    case "step": return p.body.action === "skip"
      ? fresh.some(e => e.kind === "skip" && e.step === p.body.expected_step && e.data.request_id === p.body.request_id)
      : fresh.some((e) => e.kind === "back" && e.step === p.body.step);
    case "end": return s.state === "ended";
    case "recap": return s.recap_state === "pending";
    case "brief": return s.brief_state === "pending" || s.brief_state === "ready";
    case "pause": return s.interview?.state === "paused";
    case "resume": return s.interview?.state === "running";
    case "switch": return s.mode === "tutor" && s.interview?.state === "switched_to_tutoring";
    case "hint": return false; // A read cannot establish which request recorded a hint.
  }
}

/** One read/write owner. Event-appending routes never get an automatic retry. */
export function useDsaSession(threadId: string, active: boolean, required = false) {
  const pendingStore = useStoredDraft<Pending | null>(`dsa:write:${threadId}`, null, isPending);
  const pending = useRef(pendingStore); pending.current = pendingStore;
  const [session, setSession] = useState<DsaSession | null>(null); const latest = useRef(session); latest.current = session;
  const [loading, setLoading] = useState(true); const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null); const [busy, setBusy] = useState<Action | null>(null);
  const [uncertain, setUncertain] = useState(!!pendingStore.value); const uncertainRef = useRef(uncertain); uncertainRef.current = uncertain;
  const [lastConfirmed, setLastConfirmed] = useState<Pending | null>(null);
  const [turnRunning, setTurnRunning] = useState(false);
  const [clockExpired, setClockExpired] = useState(false);
  const reader = useRef<Promise<DsaSession | null> | null>(null); const readController = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null); const live = useRef(true); const readConfirmed = useRef(false);
  const failures = useRef(0);
  const [contextStale, setContextStale] = useState(false); const stale = useRef(false);

  const refresh = useCallback(async (reconcile = false): Promise<DsaSession | null> => {
    if (writer.current && !reconcile) return latest.current;
    if (reader.current) return reader.current;
    const controller = new AbortController(); readController.current = controller;
    const promise = (async () => {
      try {
        const found = await getDsaThreadSession(threadId, controller.signal);
        if (controller.signal.aborted || !live.current) return null;
        latest.current = found; setSession(found); setError(null); failures.current = 0; readConfirmed.current = true; stale.current = false; setContextStale(false);
        if (found.interview?.state === "running" && found.interview.remaining_seconds > 0) setClockExpired(false);
        const saved = pending.current.value;
        if (saved && recorded(found, saved)) { pending.current.clear(); setLastConfirmed(saved); setUncertain(false); uncertainRef.current = false; setNotice("The server record confirms your action."); }
        return found;
      } catch (e) {
        if (controller.signal.aborted || !live.current) return null;
        failures.current++; readConfirmed.current = false;
        if (latest.current) { stale.current = true; setContextStale(true); }
        if (!required && !latest.current && e instanceof ApiError && ["not_found", "route_missing"].includes(e.code)) setError(null);
        else setError(e instanceof ApiError && e.code === "route_missing" ? "DSA practice isn't available on this server yet." : e instanceof Error ? e.message : "Couldn't refresh practice. Your drafts are kept.");
        return null;
      } finally {
        if (live.current && !controller.signal.aborted) setLoading(false);
      }
    })();
    reader.current = promise;
    try { return await promise; } finally { if (reader.current === promise) reader.current = null; }
  }, [threadId, required]);

  useEffect(() => {
    if (pendingStore.value && busy === null) { uncertainRef.current = true; setUncertain(true); }
  }, [pendingStore.value, busy]);

  useEffect(() => {
    live.current = true; void refresh();
    const visibility = () => { if (document.visibilityState === "visible" && active) void refresh(); };
    document.addEventListener("visibilitychange", visibility);
    return () => { live.current = false; readController.current?.abort(); reader.current = null; writer.current?.abort(); document.removeEventListener("visibilitychange", visibility); };
  }, [refresh, active]);
  useEffect(() => {
    if (!active || !session || session.state === "ended" && session.recap_state !== "pending") return;
    let reads = 0;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible" || writer.current || failures.current >= 3) return;
      if (session.state === "ended" && ++reads > 12) { window.clearInterval(timer); return; }
      void refresh();
    }, turnRunning ? 1500 : session.state === "ended" ? 5000 : 15000);
    return () => window.clearInterval(timer);
  }, [active, session?.id, session?.state, session?.recap_state, turnRunning, refresh]);

  const write = useCallback(async (action: Action, body: Record<string, unknown> = {}, caseId?: string): Promise<boolean> => {
    const before = latest.current;
    if (!before || stale.current || writer.current || uncertainRef.current || pending.current.value) return false;
    if (before.controls?.owner_receipts && ["notes", "code", "case"].includes(action)) body = {...body, request_id: newRequestId()};
    readController.current?.abort(); reader.current = null;
    const controller = new AbortController(); writer.current = controller;
    const saved: Pending = { action, body: { ...body }, after: before.events.at(-1)?.id ?? 0, ...(caseId ? { caseId } : {}) };
    pending.current.setValue(saved); setBusy(action); setError(null); setNotice(null); readConfirmed.current = false;
    try {
      let next: DsaSession;
      if (["pause", "resume", "hint", "switch"].includes(action)) {
        if (!before.interview_session_id) throw new ApiError({ code: "invalid", message: "The linked interview isn't available." }, 422);
        await interviewAction(before.interview_session_id, action as "pause" | "resume" | "hint" | "switch", typeof body.request_id === "string" ? body.request_id : newRequestId(), controller.signal, false);
        const updated = await getDsaThreadSession(threadId, controller.signal); next = updated;
      } else if (action === "brief") {
        await retryDsaBrief(before.problem.id, controller.signal);
        next = await getDsaThreadSession(threadId, controller.signal);
      } else if (action === "case") next = await reportDsaCase(before.id, caseId!, body as { result: "failed" | "passed" | "not_tried"; actual?: string }, controller.signal);
      else next = await writeDsaSession(before.id, action as "notes" | "code" | "step" | "end" | "recap", body, controller.signal);
      if (controller.signal.aborted || !live.current) return false;
      latest.current = next; setSession(next); stale.current = false; setContextStale(false); pending.current.clear(); setLastConfirmed(saved); setUncertain(false); setNotice("Recorded."); return true;
    } catch (e) {
      if (controller.signal.aborted || !live.current) return false;
      if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.code !== "session_ended") {
        pending.current.clear();
        if (action === "step" && e.code === "conflict") await refresh(true);
        setError(e.message); return false;
      }
      uncertainRef.current = true; setUncertain(true);
      const checked = await refresh(true);
      if (checked && recorded(checked, saved)) return true;
      setError("Couldn't confirm this action. Your draft is kept. Review the saved record before allowing another write."); return false;
    } finally {
      writer.current = null; if (live.current) { setBusy(null); setLoading(false); }
    }
  }, [threadId, refresh]);

  const acknowledge = useCallback(async () => {
    const found = await refresh();
    if (!found || !readConfirmed.current) return;
    pending.current.clear(); uncertainRef.current = false; setUncertain(false); setError(null); setNotice("Saved record checked. Nothing was resent; your local writing is kept.");
  }, [refresh]);
  const onTurnState = useCallback((running: boolean) => { setTurnRunning(running); void refresh(); }, [refresh]);
  const expireClock = useCallback(() => { setClockExpired(true); void refresh(); }, [refresh]);
  return { session, loading, error, notice, busy, uncertain, lastConfirmed, refresh, write, acknowledge, onTurnState, turnRunning, clockExpired, expireClock, contextStale,
    locked: busy !== null || uncertain || loading || contextStale, draftStorageUnavailable: pendingStore.status === "unavailable" };
}
export type DsaController = ReturnType<typeof useDsaSession>;
