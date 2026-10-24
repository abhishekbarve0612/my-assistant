import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../api/errors";
import { getVoiceStatus, saveVoiceSettings, type VoicePreferences, type VoiceStatus } from "../../api/voice";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";
import "./speech-settings.css";

interface VoiceDraft { base: VoicePreferences; value: VoicePreferences }
const isPreferences = (value: unknown): value is VoicePreferences => {
  if (!value || typeof value !== "object") return false;
  const data = value as Partial<VoicePreferences>;
  return typeof data.enabled === "boolean" && typeof data.auto_read === "boolean" && typeof data.speed === "number" && data.speed >= .5 && data.speed <= 2
    && (data.voice === null || typeof data.voice === "string") && (data.language === null || typeof data.language === "string");
};
const isDraft = (value: unknown): value is VoiceDraft | null => value === null || !!value && typeof value === "object" && "base" in value && "value" in value && isPreferences(value.base) && isPreferences(value.value);

export function SpeechSettings() {
  const [data, setData] = useState<VoiceStatus | null>(null);
  const [form, setForm] = useState<VoicePreferences | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const current = useRef(data); current.current = data;
  const draft = useStoredDraft<VoiceDraft | null>("settings:spoken-voice", null, isDraft);
  const draftRef = useRef(draft); draftRef.current = draft;
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    setLoading(true); setNotice(null);
    try {
      const loaded = await getVoiceStatus(controller.signal);
      if (controller.signal.aborted) return;
      const previous = current.current;
      let initial = loaded.settings;
      if (!previous) {
        const recovered = draftRef.current.value;
        if (recovered && JSON.stringify(recovered.base) === JSON.stringify(loaded.settings)) {
          initial = recovered.value; setStatus("Recovered unsaved voice choices.");
        } else {
          if (recovered) setStatus("Saved voice settings changed elsewhere. Your earlier draft was not applied.");
          draftRef.current.clear();
        }
      }
      setForm((value) => !value || JSON.stringify(value) === JSON.stringify(previous?.settings) ? initial : value);
      setData(loaded); setUncertain(false);
      if (previous) setStatus("Voice connection checked.");
    } catch (error) {
      if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load voice settings.", action: { label: "Retry voice settings", run: () => void load() } });
    } finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  const dirty = !!data && !!form && JSON.stringify(data.settings) !== JSON.stringify(form);
  const local = data?.server.configured && data.server.reachable && !data.server.fallback;
  const edit = (patch: Partial<VoicePreferences>) => {
    if (!form || !data) return;
    const next = { ...form, ...patch };
    setForm(next); setStatus(""); setNotice(null);
    if (JSON.stringify(next) === JSON.stringify(data.settings)) draft.clear();
    else draft.setValue({ base: data.settings, value: next });
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!form || !dirty || writer.current || loading || uncertain) return;
    const controller = new AbortController(); writer.current = controller;
    setSaving(true); setNotice(null); setStatus("");
    try {
      const saved = await saveVoiceSettings(form, controller.signal);
      if (controller.signal.aborted) return;
      setForm(saved); setData((value) => value ? { ...value, settings: saved } : value);
      draftRef.current.clear();
      setStatus("Voice settings saved.");
    } catch (error) {
      if (controller.signal.aborted) return;
      const ambiguous = !(error instanceof ApiError) || error.code === "offline" || error.code === "voice_contract" || error.status >= 500;
      setUncertain(ambiguous);
      setNotice({ message: ambiguous ? "Couldn't confirm the voice settings were saved. Your choices are kept. Reload saved settings before another change." : error.message,
        action: ambiguous ? { label: "Reload voice settings", run: () => void load() } : undefined });
    } finally { writer.current = null; if (!controller.signal.aborted) setSaving(false); }
  };
  return <div className="speech-settings">
    <Notice notice={notice} />
    {loading && <Loading label="Checking voice…" />}
    {data && form && <>
      <div className="speech-connection">
        <p><strong>{local ? "Local speech ready" : "Browser read-aloud"}</strong></p>
        <p className="muted">{local ? "Recordings and spoken replies use your configured speech server." : "The local speech server is unavailable. Read-aloud uses this browser when supported; browser or keyboard dictation is still available."}</p>
        <Button variant="outline" disabled={loading || saving} onClick={() => void load()}>Check voice connection</Button>
      </div>
      <form className="settings-form" noValidate onSubmit={(event) => void submit(event)}>
        <fieldset className="speech-fields" disabled={saving || loading || uncertain}>
          <legend className="sr-only">Voice preferences</legend>
          <label className="speech-toggle"><input type="checkbox" checked={form.enabled} onChange={(event) => edit({ enabled: event.target.checked })} />Enable voice features</label>
          <div className="field-row">
            <Field label="Spoken voice" hint={local ? "Uses the server’s default when no voice is selected." : "Browser read-aloud uses a voice for the selected language."}>
              <select value={form.voice ?? ""} disabled={!local} onChange={(event) => edit({ voice: event.target.value || null })}>
                <option value="">Configured default</option>
                {form.voice && !data.server.voices.some((voice) => voice.id === form.voice) && <option value={form.voice}>{form.voice} (saved)</option>}
                {data.server.voices.map((voice) => <option key={voice.id} value={voice.id}>{voice.label}</option>)}
              </select>
            </Field>
            <Field label="Speaking speed"><select value={form.speed} onChange={(event) => edit({ speed: Number(event.target.value) })}>
              {![.5, .75, 1, 1.25, 1.5, 1.75, 2].includes(form.speed) && <option value={form.speed}>{form.speed}× (saved)</option>}
              {[.5, .75, 1, 1.25, 1.5, 1.75, 2].map((speed) => <option key={speed} value={speed}>{speed}×{speed === 1 ? " · Normal" : ""}</option>)}
            </select></Field>
          </div>
          <Field label="Speech language" hint="A hint for transcription and browser read-aloud."><select value={form.language ?? ""} onChange={(event) => edit({ language: event.target.value || null })}>
            <option value="">Detect automatically</option><option value="en">English</option><option value="hi">Hindi</option>
            {form.language && !["en", "hi"].includes(form.language) && <option value={form.language}>{form.language} (saved)</option>}
          </select></Field>
          <label className="speech-toggle"><input type="checkbox" checked={form.auto_read} onChange={(event) => edit({ auto_read: event.target.checked })} />Read new replies automatically</label>
          <p className="muted">Automatic reading applies while voice features are enabled and the conversation is visible. Earlier replies are never read automatically.</p>
          <div className="form-actions"><Button type="submit" variant="primary" busy={saving} disabled={!dirty}>Save voice settings</Button>
            {dirty && <Button variant="outline" onClick={() => { setForm(data.settings); draft.clear(); setNotice(null); setStatus(""); }}>Discard voice changes</Button>}
            <span className="save-status" role="status">{status || (dirty ? "Unsaved voice changes" : "")}</span>
          </div>
        </fieldset>
        {dirty && draft.status === "unavailable" && <p className="muted">This browser could not store your voice draft. Save or discard it before leaving.</p>}
      </form>
    </>}
  </div>;
}
