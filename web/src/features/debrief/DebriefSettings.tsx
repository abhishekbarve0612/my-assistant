import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import { getDebriefSettings, saveDebriefSettings, type DebriefSettingsData } from "../../api/debrief";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
const valid = (v: unknown): v is DebriefSettingsData | null => v === null || !!v && typeof v === "object" && "enabled" in v && typeof v.enabled === "boolean" && "write_after" in v && typeof v.write_after === "string" && "tone" in v && ["gentle", "direct", "blunt"].includes(String(v.tone)) && "max_tasks" in v && typeof v.max_tasks === "number" && "telegram" in v && typeof v.telegram === "boolean";
export function DebriefSettings() {
  const draft = useStoredDraft<DebriefSettingsData | null>("debrief:settings", null, valid);
  const current = useRef(draft); current.current = draft;
  const [saved, setSaved] = useState<DebriefSettingsData | null>(null); const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false); const writer = useRef<AbortController | null>(null);
  const [error, setError] = useState<string | null>(null); const [uncertain, setUncertain] = useState(false); const [status, setStatus] = useState("");
  const [timeError, setTimeError] = useState<string | null>(null);
  const load = useCallback(async (signal?: AbortSignal, checking = false) => {
    setLoading(true); setError(null);
    try {
      const d = await getDebriefSettings(signal);
      if (signal?.aborted) return;
      setSaved(d); setUncertain(false);
      if (checking) setStatus(`Saved choices checked: ${d.tone}, up to ${d.max_tasks} tasks, after ${d.write_after}. Your draft is kept.`);
    } catch (e) { if (!signal?.aborted) setError(e instanceof ApiError ? e.message : "Couldn't read debrief settings."); }
    finally { if (!signal?.aborted) setLoading(false); }
  }, []);
  useEffect(() => { const controller = new AbortController(); void load(controller.signal); return () => { controller.abort(); writer.current?.abort(); }; }, [load]);
  const submit = async (event: FormEvent) => {
    event.preventDefault(); if (!draft.value || writer.current || loading || uncertain) return;
    if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(draft.value.write_after)) {
      setTimeError("Choose a local time between 00:00 and 23:59."); event.currentTarget.querySelector<HTMLInputElement>('input[type="time"]')?.focus(); return;
    }
    const value = { ...draft.value }; const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus("");
    try {
      const d = await saveDebriefSettings(value, controller.signal);
      if (!controller.signal.aborted) { setSaved(d); if (JSON.stringify(current.current.value) === JSON.stringify(value)) current.current.clear(); setStatus("Debrief settings saved."); }
    } catch (e) {
      if (!controller.signal.aborted) {
        const ambiguous = !(e instanceof ApiError) || e.status >= 500 || e.code === "offline";
        setUncertain(ambiguous); setError(ambiguous ? "Couldn't confirm the save. Check saved debrief settings before saving again. Your choices are kept." : e.message);
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const value = draft.value ?? saved;
  const update = (patch: Partial<DebriefSettingsData>) => { if (value) draft.setValue({ ...value, ...patch }); };
  return <form onSubmit={submit} className="settings-form" noValidate>
    {loading && <Loading label="Loading debrief settings…" />}
    {error && <Notice notice={{ message: error, action: { label: "Check saved debrief settings", run: () => void load(undefined, true) } }} />}
    {value && <fieldset disabled={busy || loading || uncertain}><legend className="sr-only">Daily debrief settings</legend>
      <label className="checkbox-row"><input type="checkbox" checked={value.enabled} onChange={(e) => update({ enabled: e.target.checked })} />Write a daily practice debrief</label>
      <div className="field-row"><Field label="Write after" error={timeError ?? undefined} hint="In your configured timezone. The host must be running."><input required type="time" value={value.write_after} onChange={(e) => { setTimeError(null); update({ write_after: e.target.value }); }} /></Field>
      <Field label="Debrief tone"><select value={value.tone} onChange={(e) => update({ tone: e.target.value as DebriefSettingsData["tone"] })}><option value="gentle">Gentle</option><option value="direct">Direct</option><option value="blunt">Blunt</option></select></Field></div>
      <Field label="Maximum focus tasks"><select value={value.max_tasks} onChange={(e) => update({ max_tasks: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}</select></Field>
      <label className="checkbox-row"><input type="checkbox" checked={value.telegram} onChange={(e) => update({ telegram: e.target.checked })} />Include two debrief lines in the Telegram morning message</label>
      <p className="muted">Learning feedback only. Personal Me records stay outside the debrief. No practice means no daily card.</p>
      <Button type="submit" variant="primary" busy={busy} disabled={!draft.value}>Save debrief settings</Button>
    </fieldset>}
    {draft.status === "unavailable" && <p className="muted">These choices cannot be kept in this browser after you leave.</p>}
    <p role="status" className="save-status">{status}</p>
  </form>;
}
