import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, listRoutine, newRequestId, setRoutineEnabled } from "../../api/client";
import type { RoutineItem } from "../../api/contracts";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import "./reminder-settings.css";
export { ReminderSettingsSection } from "./ReminderSettings";

const ROUTINE_HINT: Record<RoutineItem["kind"], string> = {
  eye_break: "Every hour inside your work hours.",
  stretch: "Every 90 minutes inside your work hours.",
  lunch: "At your lunch time from About me.",
  wind_down: "An hour before your sleep time.",
  custom: "",
};

/** Every nudge type starts off; each turns on or off with one tap. Quiet hours always win. */
export function RoutineSettings() {
  const [items, setItems] = useState<RoutineItem[] | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    setNotice(null); setLoading(true);
    try { const found = await listRoutine(controller.signal); if (!controller.signal.aborted) setItems(found); }
    catch (failure) { if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load routine nudges.", action: { label: "Retry routine nudges", run: () => void load() } }); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);

  const toggle = async (item: RoutineItem) => {
    if (writer.current || loading) return;
    const controller = new AbortController(); writer.current = controller;
    setNotice(null); setBusy(true); setStatus(`Saving ${item.title}…`);
    try {
      const next = await setRoutineEnabled(item.id, !item.enabled, newRequestId(), controller.signal);
      if (controller.signal.aborted) return;
      setItems((previous) => previous?.map((i) => i.id === next.id ? next : i) ?? null);
      setStatus(`${next.title} ${next.enabled ? "on" : "off"}.`);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setStatus("");
        setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't confirm that nudge preference. Recheck saved nudges.", action: { label: "Retry routine nudges", run: () => void load() } });
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <section className="settings-section" aria-labelledby="routine-heading">
    <h2 id="routine-heading">Routine nudges</h2>
    <p className="section-intro">Small reminders for breaks and routine. All start off; none arrive in quiet hours.</p>
    <Notice notice={notice} />
    {!items && !notice && <Loading label="Loading routine nudges…" />}
    {items && <ul className="toggle-list">
      {items.map((item) => <li key={item.id}>
        <label className="toggle">
          <input type="checkbox" disabled={busy || loading} checked={item.enabled} onChange={() => void toggle(item)} />
          <span><strong>{item.title}</strong>{ROUTINE_HINT[item.kind] && <small>{ROUTINE_HINT[item.kind]}</small>}</span>
        </label>
      </li>)}
    </ul>}
    <p className="save-status" role="status">{status}</p>
  </section>;
}
