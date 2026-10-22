import { useEffect, useId, useState, type FormEvent } from "react";
import { ApiError, getReminderSettings, listRoutine, patchReminderSettings, setRoutineEnabled } from "../../api/client";
import type { ReminderSettings, RoutineItem } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";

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
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { listRoutine().then(setItems, (failure) => setError(failure instanceof ApiError ? failure.message : "Couldn't load routine nudges.")); }, []);

  const toggle = async (item: RoutineItem) => {
    setError(null);
    setItems((previous) => previous?.map((i) => (i.id === item.id ? { ...i, enabled: !item.enabled } : i)) ?? null);
    try {
      const next = await setRoutineEnabled(item.id, !item.enabled);
      setItems((previous) => previous?.map((i) => (i.id === next.id ? next : i)) ?? null);
    } catch (failure) {
      setItems((previous) => previous?.map((i) => (i.id === item.id ? item : i)) ?? null);
      setError(failure instanceof ApiError ? failure.message : "Couldn't change that nudge.");
    }
  };

  return <section className="settings-section" aria-labelledby="routine-heading">
    <h2 id="routine-heading">Routine nudges</h2>
    <p className="section-intro">Small reminders for breaks and routine. All start off; none arrive in quiet hours.</p>
    {error && <Notice notice={{ message: error }} />}
    {!items && !error && <Loading />}
    {items && <ul className="toggle-list">
      {items.map((item) => <li key={item.id}>
        <label className="toggle">
          <input type="checkbox" checked={item.enabled} onChange={() => void toggle(item)} />
          <span><strong>{item.title}</strong>{ROUTINE_HINT[item.kind] && <small>{ROUTINE_HINT[item.kind]}</small>}</span>
        </label>
      </li>)}
    </ul>}
  </section>;
}

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** When reminders arrive, how many a day, and whether this browser shows them. */
export function ReminderSettingsSection() {
  const id = useId();
  const [settings, setSettings] = useState<ReminderSettings | null>(null);
  const [draft, setDraft] = useState<ReminderSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  useEffect(() => {
    getReminderSettings().then((found) => { setSettings(found); setDraft(found); }, (failure) => setError(failure instanceof ApiError ? failure.message : "Couldn't load reminder settings."));
  }, []);
  if (error && !draft) return <section className="settings-section" aria-labelledby={`${id}-h`}><h2 id={`${id}-h`}>Reminders</h2><Notice notice={{ message: error }} /></section>;
  if (!draft || !settings) return <Loading />;

  const set = <K extends keyof ReminderSettings>(key: K, value: ReminderSettings[K]) => setDraft({ ...draft, [key]: value });
  const changed = (Object.keys(draft) as (keyof ReminderSettings)[]).filter((key) => draft[key] !== settings[key]);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true); setError(null); setStatus("");
    try {
      if (draft.browser_notifications && !settings.browser_notifications && "Notification" in window && Notification.permission === "default") {
        await Notification.requestPermission();
      }
      const saved = await patchReminderSettings(Object.fromEntries(changed.map((key) => [key, draft[key]])));
      setSettings(saved); setDraft(saved); setStatus("Saved.");
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't save reminder settings.");
    } finally { setBusy(false); }
  };

  const blocked = "Notification" in window && Notification.permission === "denied";
  return <section className="settings-section" aria-labelledby={`${id}-h`}>
    <h2 id={`${id}-h`}>Reminders</h2>
    <p className="section-intro">At most a few a day. Reminders also go to your Assistant calendar when it's connected.</p>
    <form className="settings-form" onSubmit={save}>
      <div className="field-row">
        <Field label="Quiet from"><input type="time" value={draft.quiet_start} onChange={(e) => set("quiet_start", e.target.value)} /></Field>
        <Field label="Quiet until"><input type="time" value={draft.quiet_end} onChange={(e) => set("quiet_end", e.target.value)} /></Field>
        <Field label="Task reminders a day"><select value={draft.max_action_reminders} onChange={(e) => set("max_action_reminders", Number(e.target.value))}>
          {[0, 1, 2, 3].map((n) => <option key={n} value={n}>{n === 0 ? "None" : n}</option>)}
        </select></Field>
      </div>
      <div className="field-row">
        <Field label="Remind me of today's work at"><input type="time" value={draft.commission_time} onChange={(e) => set("commission_time", e.target.value)} /></Field>
        <Field label="Morning planning prompt" hint="Leave empty for none."><input type="time" value={draft.morning_prompt ?? ""} onChange={(e) => set("morning_prompt", e.target.value || null)} /></Field>
        <Field label="Evening summary at" hint="17:00 or later. Leave empty for none."><input type="time" min="17:00" value={draft.evening_summary_time ?? ""} onChange={(e) => set("evening_summary_time", e.target.value || null)} /></Field>
      </div>
      <div className="field-row">
        <Field label="Weekly check-in day"><select value={draft.weekly_checkin_day ?? ""} onChange={(e) => set("weekly_checkin_day", e.target.value === "" ? null : Number(e.target.value))}>
          <option value="">No reminder</option>
          {DAYS.map((day, i) => <option key={day} value={i}>{day}</option>)}
        </select></Field>
        <Field label="Weekly check-in time"><input type="time" value={draft.weekly_checkin_time} onChange={(e) => set("weekly_checkin_time", e.target.value)} /></Field>
      </div>
      <label className="toggle">
        <input type="checkbox" checked={draft.browser_notifications} onChange={(e) => set("browser_notifications", e.target.checked)} />
        <span><strong>Show reminders as browser notifications</strong>
          <small>{blocked ? "This browser is blocking notifications for the assistant; allow them in the browser's site settings." : "While the assistant is open in a tab."}</small></span>
      </label>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!changed.length}>Save reminders</Button>
        <p className="save-status" role="status">{status}</p>
      </div>
    </form>
  </section>;
}
