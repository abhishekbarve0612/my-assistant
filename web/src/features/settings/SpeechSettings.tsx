import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../api/errors";
import { getVoiceStatus, saveVoiceSettings, type VoicePreferences, type VoiceStatus } from "../../api/voice";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";
import "./speech-settings.css";

const LIVE_PAUSES = [1000, 1400, 2000, 3000];
const LIVE_IDLE = [20, 35, 60, 120];
const LIVE_INTERVIEW_IDLE = [60, 90, 120, 180];
const seconds = (value: number) => value >= 60 && value % 60 === 0 ? `${value / 60} min` : `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })} s`;

interface VoiceDraft { base: VoicePreferences; value: VoicePreferences }
const isPreferences = (value: unknown): value is VoicePreferences => {
  if (!value || typeof value !== "object") return false;
  const data = value as Partial<VoicePreferences>;
  return typeof data.enabled === "boolean" && typeof data.auto_read === "boolean" && typeof data.speed === "number" && data.speed >= .5 && data.speed <= 2
    && (data.voice === null || typeof data.voice === "string") && (data.language === null || typeof data.language === "string")
    && (data.live_mode === undefined || data.live_mode === "rich" || data.live_mode === "conversational");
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
          <p className="muted">New replies start speaking sentence by sentence while they are written, when voice is enabled and the conversation is visible. Earlier replies are never read automatically.</p>
          <fieldset className="speech-live" disabled={!local}>
            <legend>Live voice</legend>
            <p className="muted">{local ? "A hands-free conversation: it listens, sends what you say when you pause, and speaks the reply as it is written."
              : "Live voice needs the local speech server (setup step 10), because it writes down what you say on this Mac."}</p>
            <Field label="Response style" hint="Rich renders full replies with code on screen while speaking prose; conversational is audio-first.">
              <select value={form.live_mode} onChange={(event) => edit({ live_mode: event.target.value as "rich" | "conversational" })}>
                <option value="rich">Rich · Code & markdown on screen, prose spoken</option>
                <option value="conversational">Conversational · Short, audio-first</option>
              </select>
            </Field>
            <div className="field-row">
              <Field label="Pause that ends your turn" hint="Interviews wait at least 2.2 seconds."><select value={form.live_pause_ms} onChange={(event) => edit({ live_pause_ms: Number(event.target.value) })}>
                {!LIVE_PAUSES.includes(form.live_pause_ms) && <option value={form.live_pause_ms}>{seconds(form.live_pause_ms / 1000)} (saved)</option>}
                {LIVE_PAUSES.map((ms) => <option key={ms} value={ms}>{seconds(ms / 1000)}{ms === 1400 ? " · Default" : ""}</option>)}
              </select></Field>
              <Field label="Turn off after quiet" hint="Counts only while it is listening."><select value={form.live_idle_seconds} onChange={(event) => edit({ live_idle_seconds: Number(event.target.value) })}>
                {!LIVE_IDLE.includes(form.live_idle_seconds) && <option value={form.live_idle_seconds}>{seconds(form.live_idle_seconds)} (saved)</option>}
                {LIVE_IDLE.map((s) => <option key={s} value={s}>{seconds(s)}{s === 35 ? " · Default" : ""}</option>)}
              </select></Field>
              <Field label="In interviews, turn off after"><select value={form.live_interview_idle_seconds} onChange={(event) => edit({ live_interview_idle_seconds: Number(event.target.value) })}>
                {!LIVE_INTERVIEW_IDLE.includes(form.live_interview_idle_seconds) && <option value={form.live_interview_idle_seconds}>{seconds(form.live_interview_idle_seconds)} (saved)</option>}
                {LIVE_INTERVIEW_IDLE.map((s) => <option key={s} value={s}>{seconds(s)}{s === 90 ? " · Default" : ""}</option>)}
              </select></Field>
            </div>
            <label className="speech-toggle"><input type="checkbox" checked={form.live_interrupt} onChange={(event) => edit({ live_interrupt: event.target.checked })} />Interrupt a reply by speaking over it</label>
            <p className="muted">If replies stop by themselves on speakers, the microphone is hearing them: use headphones or turn this off and tap Interrupt instead.</p>
          </fieldset>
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
