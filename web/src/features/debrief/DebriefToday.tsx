import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getSettings } from "../../api/client";
import { getDebrief, getTodayDebrief, runDebrief, type Debrief } from "../../api/debrief";
import { useStoredDraft } from "../../drafts";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { DebriefCard } from "./DebriefCard";

const isRun = (v: unknown): v is string | null => v === null || typeof v === "string";
export function ownerEvening(zone: string, now = new Date()) {
  return Number(new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", hourCycle: "h23" }).format(now)) >= 17;
}
export function DebriefToday({ onPlanChanged }: { onPlanChanged?: () => void }) {
  const [record, setRecord] = useState<Debrief | null>(null); const [available, setAvailable] = useState(false);
  const [zone, setZone] = useState<string | null>(null); const [now, setNow] = useState(() => new Date());
  const [error, setError] = useState<string | null>(null); const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false); const writer = useRef<AbortController | null>(null);
  const [pollStopped, setPollStopped] = useState(false);
  const pending = useStoredDraft<string | null>("debrief:owner-run", null, isRun);
  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const d = await getTodayDebrief(signal);
      if (!signal?.aborted) { setRecord(d); setAvailable(true); setError(null); }
    } catch (e) {
      if (!signal?.aborted && !(e instanceof ApiError && ["route_missing", "not_found"].includes(e.code))) setError("Couldn't load the daily debrief.");
    }
  }, []);
  useEffect(() => {
    const controller = new AbortController(); void load(controller.signal);
    getSettings(controller.signal).then((s) => { if (!controller.signal.aborted) setZone(s.timezone); }, () => {});
    const clock = window.setInterval(() => setNow(new Date()), 60_000);
    return () => { controller.abort(); writer.current?.abort(); window.clearInterval(clock); };
  }, [load]);
  useEffect(() => {
    setPollStopped(false);
    if (record?.state !== "writing") return;
    const controller = new AbortController(); let reads = 0; let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      if (controller.signal.aborted) return;
      if (++reads > 12) { setPollStopped(true); return; }
      try {
        const d = await getDebrief(record.id, controller.signal);
        if (controller.signal.aborted) return;
        setRecord(d);
        if (d.state !== "writing") { if (d.origin === "schedule") onPlanChanged?.(); return; }
      } catch { if (controller.signal.aborted) return; }
      timer = setTimeout(() => void poll(), 2500);
    };
    timer = setTimeout(() => void poll(), 2500);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [record?.id, record?.state, onPlanChanged]);
  const checkRun = async () => {
    if (writer.current) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true);
    try {
      const d = await getTodayDebrief(controller.signal);
      if (!controller.signal.aborted) { setRecord(d); pending.clear(); setError(null); setStatus("Latest debrief checked; nothing was resent. A new run counts toward the twice-daily limit."); }
    } catch { if (!controller.signal.aborted) setError("Couldn't check the latest debrief. Keep this pending until it can be read."); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const run = async () => {
    if (writer.current || pending.value) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus(""); pending.setValue(new Date().toISOString());
    try {
      const d = await runDebrief(controller.signal);
      if (!controller.signal.aborted) { setRecord(d); pending.clear(); }
    } catch (e) {
      if (!controller.signal.aborted) {
        if (e instanceof ApiError && e.status >= 400 && e.status < 500) { pending.clear(); setError(e.message); }
        else setError("Couldn't confirm the request. Check the latest debrief before starting another.");
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  if (!available && !error) return null;
  const change = (d: Debrief) => { setRecord(d); onPlanChanged?.(); };
  return <section aria-label="Practice debrief">
    {record?.state === "writing" && <div className="card"><p role="status">Looking over {record.origin === "owner" ? "today" : "yesterday"}…</p>{pollStopped && <><p className="muted">Still being written. Checking has paused.</p><Button onClick={() => void load()}>Check debrief status</Button></>}</div>}
    {record && ["ready", "dismissed"].includes(record.state) && <DebriefCard key={record.id} record={record} onChange={change} />}
    {record?.state === "skipped" && record.origin === "owner" && <p className="muted">{record.reason ?? "No practice recorded today yet."}</p>}
    {error && !pending.value && <Notice notice={{ message: error, action: { label: "Check daily debrief", run: () => void load() } }} />}
    {pending.value && <Notice notice={{ message: error ?? "A previous request needs checking.", action: { label: "Check latest debrief", run: () => void checkRun() } }} />}
    {available && zone && ownerEvening(zone, now) && <div className="card-actions"><Button variant="outline" busy={busy} disabled={!!pending.value || record?.state === "writing"} onClick={() => void run()}>Look over today so far</Button><span className="muted">Findings only · up to twice a day · uses your model budget</span></div>}
    <p role="status" className="save-status">{status}</p>
    {record && <p><Link to="/me#daily-debrief-history">Past debriefs</Link></p>}
  </section>;
}
