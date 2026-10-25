import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import { getEditorPreferences, saveEditorPreferences, type EditorPreferences } from "../../api/editors";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";

interface Fields { nudges: boolean; stuck_minutes: string; hourly_cap: string; keep_days: string; excludes: string }
interface Draft { base: string; value: Fields; pending: boolean }
const valid = (v: unknown): v is Draft | null => {
  if (v === null) return true;
  if (!v || typeof v !== "object" || !("base" in v) || typeof v.base !== "string" || !("pending" in v) || typeof v.pending !== "boolean" || !("value" in v) || !v.value || typeof v.value !== "object") return false;
  const value = v.value as Partial<Fields>;
  return typeof value.nudges === "boolean" && [value.stuck_minutes, value.hourly_cap, value.keep_days, value.excludes].every((s) => typeof s === "string");
};
const fields = (v: EditorPreferences): Fields => ({ nudges: v.nudges, stuck_minutes: String(v.stuck_minutes), hourly_cap: String(v.hourly_cap), keep_days: String(v.keep_days), excludes: v.excludes.join("\n") });
const preferences = (v: Fields): EditorPreferences => ({ nudges: v.nudges, stuck_minutes: Number(v.stuck_minutes), hourly_cap: Number(v.hourly_cap), keep_days: Number(v.keep_days), excludes: [...new Set(v.excludes.split("\n").map((s) => s.trim()).filter(Boolean))] });

export function EditorPreferenceForm() {
  const [saved, setSaved] = useState<EditorPreferences | null>(null); const [value, setValue] = useState<Fields | null>(null);
  const [error, setError] = useState<string | null>(null); const [errors, setErrors] = useState<Partial<Record<keyof Fields, string>>>({});
  const [status, setStatus] = useState(""); const [stale, setStale] = useState(false); const [fresh, setFresh] = useState(false);
  const [loading, setLoading] = useState(true); const [busy, setBusy] = useState(false);
  const draft = useStoredDraft<Draft | null>("settings:editors", null, valid); const latest = useRef(draft); latest.current = draft;
  const reader = useRef<AbortController | null>(null); const writer = useRef<AbortController | null>(null); const form = useRef<HTMLFormElement>(null);
  const load = useCallback(async (reconcile = false) => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller; setLoading(true); setError(null); setFresh(false);
    try {
      const found = await getEditorPreferences(controller.signal); if (controller.signal.aborted) return;
      const stored = latest.current.value; setSaved(found); setFresh(true);
      if (reconcile && stored?.pending && JSON.stringify(found) === JSON.stringify(preferences(stored.value))) { setValue(fields(found)); latest.current.clear(); setStale(false); setStatus("Editor preferences confirmed saved."); }
      else if (stored && stored.base === JSON.stringify(found)) { setValue(stored.value); setStale(false); if (reconcile) latest.current.setValue({ ...stored, pending: false }); }
      else if (stored) { setValue(stored.value); setStale(true); if (reconcile) latest.current.setValue({ ...stored, pending: false }); setError("Saved editor preferences changed. Your draft is kept. Discard it to use the saved preferences before making another change."); }
      else { setValue(fields(found)); setStale(false); }
    } catch (e) { if (!controller.signal.aborted) setError(e instanceof ApiError ? e.message : "Couldn't load editor preferences. Your input is kept."); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  const pending = draft.value?.pending === true;
  const locked = loading || busy || pending || stale || !fresh;
  const change = (patch: Partial<Fields>) => { if (!value || !saved || locked) return; const next = { ...value, ...patch }; setValue(next); setError(null); setErrors({}); setStatus(""); draft.setValue({ base: JSON.stringify(saved), value: next, pending: false }); };
  const save = async (e: FormEvent) => {
    e.preventDefault(); if (!value || !saved || locked || writer.current) return;
    const invalid: Partial<Record<keyof Fields, string>> = {};
    for (const [key, min, max] of [["stuck_minutes", 2, 30], ["hourly_cap", 1, 6], ["keep_days", 0, 365]] as const) {
      const n = Number(value[key]); if (!value[key].trim() || !Number.isInteger(n) || n < min || n > max) invalid[key] = `Enter a whole number from ${min} to ${max}.`;
    }
    const payload = preferences(value);
    if (payload.excludes.length > 40 || payload.excludes.some((p) => p.length > 200)) invalid.excludes = "Use at most 40 patterns, each up to 200 characters.";
    setErrors(invalid);
    if (Object.keys(invalid).length) { requestAnimationFrame(() => form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()); return; }
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus(""); draft.setValue({ base: JSON.stringify(saved), value, pending: true });
    try { const found = await saveEditorPreferences(payload, controller.signal); if (!controller.signal.aborted) { setSaved(found); setValue(fields(found)); draft.clear(); setStatus("Editor preferences saved."); } }
    catch (e) { if (!controller.signal.aborted) { const uncertain = !(e instanceof ApiError) || e.code === "offline" || e.status >= 500; if (!uncertain) draft.setValue({ base: JSON.stringify(saved), value, pending: false }); setError(uncertain ? "Couldn't confirm the preference save. Check saved editor preferences before another change." : e.message); } }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  return <section className="settings-section" aria-label="Editor preferences"><h3>Code sharing and nudges</h3>
    <Notice notice={error ? { message: error, action: { label: "Check saved editor preferences", run: () => void load(true) } } : null} />
    {loading && !value && <Loading label="Loading editor preferences…" />}
    {value && <form ref={form} className="settings-form" noValidate onSubmit={save}><fieldset disabled={locked}>
      <label className="check-control"><input type="checkbox" checked={value.nudges} onChange={(e) => change({ nudges: e.target.checked })} />Offer a nudge when I seem stuck</label>
      <div className="field-row"><Field label="After this many minutes" error={errors.stuck_minutes}><input type="number" min={2} max={30} value={value.stuck_minutes} onChange={(e) => change({ stuck_minutes: e.target.value })} /></Field><Field label="Maximum nudges per hour" error={errors.hourly_cap}><input type="number" min={1} max={6} value={value.hourly_cap} onChange={(e) => change({ hourly_cap: e.target.value })} /></Field></div>
      <Field label="Never send these files" error={errors.excludes} hint="Extra glob patterns, one per line. Secrets, build output and .gitignore entries are excluded automatically."><textarea rows={3} value={value.excludes} onChange={(e) => change({ excludes: e.target.value })} /></Field>
      <Field label="Delete file copies after this many days" error={errors.keep_days} hint="After a linked session ends. Zero removes copies on the next cleanup."><input type="number" min={0} max={365} value={value.keep_days} onChange={(e) => change({ keep_days: e.target.value })} /></Field>
      <Button type="submit" variant="outline" busy={busy} disabled={locked || !!saved && JSON.stringify(fields(saved)) === JSON.stringify(value)}>Save editor preferences</Button>
    </fieldset><div className="form-actions"><Button disabled={loading || busy || pending || !saved} onClick={() => { setValue(fields(saved!)); draft.clear(); setError(null); setErrors({}); setStale(false); }}>Discard editor changes</Button></div>
      <p className="muted">{pending ? "An earlier save is unconfirmed. Check saved preferences; nothing will be replayed." : draft.status === "unavailable" ? "Draft recovery is unavailable. Keep this screen open until saved." : "Unfinished editor preferences recover on this device."}</p>
      {pending && !error && <Button disabled={busy || loading} onClick={() => void load(true)}>Check saved editor preferences</Button>}<p role="status">{status}</p>
    </form>}
  </section>;
}
