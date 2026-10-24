import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, getReminderSettings, newRequestId, patchReminderSettings } from "../../api/client";
import type { ReminderSettings } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

const KEYS: (keyof ReminderSettings)[] = ["quiet_start", "quiet_end", "max_action_reminders", "browser_notifications", "morning_prompt", "weekly_checkin_day", "weekly_checkin_time", "commission_time", "evening_summary_time"];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const same = (a: ReminderSettings, b: ReminderSettings) => KEYS.every((key) => a[key] === b[key]);
interface ReminderDraft { base: ReminderSettings; value: ReminderSettings; requestId: string }
function isSettings(value: unknown): value is ReminderSettings {
  if (!value || typeof value !== "object") return false;
  const data = value as Partial<ReminderSettings>;
  return [data.quiet_start, data.quiet_end, data.weekly_checkin_time, data.commission_time].every((time) => typeof time === "string")
    && [data.morning_prompt, data.evening_summary_time].every((time) => time === null || typeof time === "string")
    && Number.isInteger(data.max_action_reminders) && data.max_action_reminders! >= 0 && data.max_action_reminders! <= 3
    && (data.weekly_checkin_day === null || Number.isInteger(data.weekly_checkin_day) && data.weekly_checkin_day! >= 0 && data.weekly_checkin_day! <= 6)
    && typeof data.browser_notifications === "boolean";
}
const validDraft = (value: unknown): value is ReminderDraft | null => value === null || !!value && typeof value === "object" && "base" in value && "value" in value && "requestId" in value
  && isSettings(value.base) && isSettings(value.value) && typeof value.requestId === "string" && !!value.requestId;
const permission = () => typeof Notification === "undefined" ? "unsupported" : Notification.permission;
type Errors = Partial<Record<keyof ReminderSettings, string>>;

/** Reminder choices use explicit saves and the same local recovery contract as voice settings. */
export function ReminderSettingsSection() {
  const [settings, setSettings] = useState<ReminderSettings | null>(null);
  const [form, setForm] = useState<ReminderSettings | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [validationRun, setValidationRun] = useState(0);
  const [notificationPermission, setNotificationPermission] = useState(permission);
  const draft = useStoredDraft<ReminderDraft | null>("settings:reminders", null, validDraft);
  const draftRef = useRef(draft); draftRef.current = draft;
  const requestId = useRef(newRequestId());
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const formElement = useRef<HTMLFormElement>(null);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    setLoading(true); setNotice(null);
    try {
      const found = await getReminderSettings(controller.signal);
      if (controller.signal.aborted) return;
      if (!isSettings(found)) throw new Error("Invalid reminder response");
      const recovered = draftRef.current.value;
      let initial = found;
      if (recovered && same(recovered.value, found)) { draftRef.current.clear(); setStatus("Reminders saved."); }
      else if (recovered && same(recovered.base, found)) { initial = recovered.value; requestId.current = recovered.requestId; setStatus("Recovered unsaved reminder choices."); }
      else {
        draftRef.current.clear();
        if (recovered) setStatus("Reminder settings changed elsewhere. Your earlier draft was not applied.");
      }
      setSettings(found); setForm(initial); setErrors({}); setUncertain(false);
    } catch (error) {
      if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load reminder settings.", action: { label: "Retry reminders", run: () => void load() } });
    } finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  useEffect(() => { if (validationRun) formElement.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(); }, [validationRun]);
  const dirty = !!settings && !!form && !same(settings, form);
  const locked = loading || saving || uncertain;
  const edit = <K extends keyof ReminderSettings>(key: K, value: ReminderSettings[K]) => {
    if (!form || !settings || locked) return;
    const next = { ...form, [key]: value };
    requestId.current = newRequestId(); setForm(next); setStatus(""); setNotice(null);
    setErrors((current) => ({ ...current, [key]: undefined }));
    if (same(next, settings)) draft.clear(); else draft.setValue({ base: settings, value: next, requestId: requestId.current });
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!settings || !form || !dirty || writer.current || locked) return;
    const invalid: Errors = {};
    for (const [key, label] of [["quiet_start", "quiet hours to start"], ["quiet_end", "quiet hours to end"], ["commission_time", "today's work reminder"], ["weekly_checkin_time", "the weekly check-in"]] as const) {
      if (!TIME.test(form[key])) invalid[key] = `Choose a time for ${label}.`;
    }
    if (form.morning_prompt !== null && !TIME.test(form.morning_prompt)) invalid.morning_prompt = "Choose a morning time or clear the field.";
    if (form.evening_summary_time !== null && (!TIME.test(form.evening_summary_time) || form.evening_summary_time < "17:00")) invalid.evening_summary_time = "Choose 17:00 or later, or clear the field.";
    setErrors(invalid);
    if (Object.keys(invalid).length) { setValidationRun((run) => run + 1); return; }
    const controller = new AbortController(); writer.current = controller;
    setSaving(true); setNotice(null); setStatus("");
    let access = permission();
    try {
      if (form.browser_notifications && !settings.browser_notifications && access === "default") {
        try { access = await Notification.requestPermission(); } catch { access = permission(); }
        setNotificationPermission(access);
      }
      if (controller.signal.aborted) return;
      const changes = Object.fromEntries(KEYS.filter((key) => settings[key] !== form[key]).map((key) => [key, form[key]]));
      const saved = await patchReminderSettings(changes, requestId.current, controller.signal);
      if (controller.signal.aborted) return;
      if (!isSettings(saved)) throw new Error("Invalid reminder response");
      setSettings(saved); setForm(saved); draftRef.current.clear(); requestId.current = newRequestId();
      setStatus(saved.browser_notifications && access !== "granted" ? access === "denied" ? "Reminders saved. Notifications are blocked in this browser." : "Reminders saved. Browser notifications are unavailable or not permitted here." : "Reminders saved.");
    } catch (error) {
      if (controller.signal.aborted) return;
      const ambiguous = !(error instanceof ApiError) || error.code === "offline" || error.status >= 500;
      setUncertain(ambiguous);
      setNotice({ message: ambiguous ? "Couldn't confirm reminder settings were saved. Your choices are kept. Reload saved reminders before another change." : error.message,
        action: ambiguous ? { label: "Reload saved reminders", run: () => void load() } : undefined });
    } finally { writer.current = null; if (!controller.signal.aborted) setSaving(false); }
  };
  return <section className="settings-section" aria-labelledby="reminders-heading">
    <h2 id="reminders-heading" tabIndex={-1}>Reminders</h2>
    <p className="section-intro">At most a few a day. Reminders also go to your Assistant calendar when it's connected. Times use your saved time zone.</p>
    <Notice notice={notice} />
    {loading && <Loading label="Loading reminder settings…" />}
    {settings && form && <form className="settings-form" noValidate ref={formElement} onSubmit={(event) => void save(event)}>
      <fieldset className="reminder-fields" disabled={locked}>
        <legend className="sr-only">Reminder preferences</legend>
        <div className="field-row">
          <Field label="Quiet from" error={errors.quiet_start}><input type="time" value={form.quiet_start} onChange={(e) => edit("quiet_start", e.target.value)} /></Field>
          <Field label="Quiet until" error={errors.quiet_end}><input type="time" value={form.quiet_end} onChange={(e) => edit("quiet_end", e.target.value)} /></Field>
          <Field label="Task reminders a day"><select value={form.max_action_reminders} onChange={(e) => edit("max_action_reminders", Number(e.target.value))}>{[0, 1, 2, 3].map((n) => <option key={n} value={n}>{n === 0 ? "None" : n}</option>)}</select></Field>
        </div>
        <div className="field-row">
          <Field label="Remind me of today's work at" error={errors.commission_time}><input type="time" value={form.commission_time} onChange={(e) => edit("commission_time", e.target.value)} /></Field>
          <Field label="Morning planning prompt" error={errors.morning_prompt} hint="Leave empty for none."><input type="time" value={form.morning_prompt ?? ""} onChange={(e) => edit("morning_prompt", e.target.value || null)} /></Field>
          <Field label="Evening summary at" error={errors.evening_summary_time} hint="17:00 or later. Leave empty for none."><input type="time" min="17:00" value={form.evening_summary_time ?? ""} onChange={(e) => edit("evening_summary_time", e.target.value || null)} /></Field>
        </div>
        <div className="field-row">
          <Field label="Weekly check-in day"><select value={form.weekly_checkin_day ?? ""} onChange={(e) => edit("weekly_checkin_day", e.target.value === "" ? null : Number(e.target.value))}><option value="">No reminder</option>{DAYS.map((day, i) => <option key={day} value={i}>{day}</option>)}</select></Field>
          <Field label="Weekly check-in time" error={errors.weekly_checkin_time}><input type="time" value={form.weekly_checkin_time} onChange={(e) => edit("weekly_checkin_time", e.target.value)} /></Field>
        </div>
        <label className="toggle"><input type="checkbox" checked={form.browser_notifications} onChange={(e) => edit("browser_notifications", e.target.checked)} /><span><strong>Show reminders as browser notifications</strong><small>{notificationPermission === "denied" ? "This browser blocks notifications. Allow them in its site settings." : notificationPermission === "unsupported" ? "This browser does not support notifications. Other reminder channels remain available." : "While the assistant is open in a tab."}</small></span></label>
        <div className="form-actions"><Button type="submit" variant="primary" busy={saving} disabled={!dirty}>Save reminders</Button>{dirty && <Button variant="outline" onClick={() => { setForm(settings); draft.clear(); setErrors({}); setNotice(null); setStatus(""); }}>Discard reminder changes</Button>}</div>
      </fieldset>
      {dirty && draft.status === "unavailable" && <p className="muted">This browser could not store your reminder draft. Save or discard it before leaving.</p>}
    </form>}
    <p className="save-status" role="status">{status || (dirty ? "Unsaved reminder changes" : "")}</p>
  </section>;
}
