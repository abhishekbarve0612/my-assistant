import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { Health } from "../../api/contracts";
import { ApiError } from "../../api/errors";
import { getModelCatalog, getModelSettings, setPrimaryModel, type ModelOption, type ModelSettingsData } from "../../api/models";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import "./model-settings.css";

interface Loaded { models: ModelOption[]; settings: ModelSettingsData }
interface ModelDraft { primary: string | null; basePrimary: string | null }
const isModelDraft = (value: unknown): value is ModelDraft | null => {
  if (value === null) return true;
  if (typeof value !== "object" || !value) return false;
  const draft = value as Record<string, unknown>;
  return (draft.primary === null || typeof draft.primary === "string") && (draft.basePrimary === null || typeof draft.basePrimary === "string");
};
const costLabel = (kind: ModelOption["costKind"]): string =>
  kind === "free" ? "Free model" : kind === "priced" ? "Paid model" : kind === "local" ? "Local model" : kind === "unpriced" ? "Paid model · price unavailable" : "Pricing not reported";

export function ModelSettings({ providerMode }: { providerMode: Health["provider_mode"] }) {
  const [data, setData] = useState<Loaded | null>(null);
  const [selection, setSelection] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const loadingRequest = useRef<AbortController | null>(null);
  const savingRequest = useRef<AbortController | null>(null);
  const draft = useStoredDraft<ModelDraft | null>("settings:primary-model", null, isModelDraft);
  const draftRef = useRef(draft);
  draftRef.current = draft;

  const load = useCallback(async () => {
    loadingRequest.current?.abort();
    const controller = new AbortController();
    loadingRequest.current = controller;
    setLoading(true); setNotice(null); setStatus("");
    try {
      const [models, settings] = await Promise.all([getModelCatalog(controller.signal), getModelSettings(controller.signal)]);
      if (controller.signal.aborted) return;
      const recovered = draftRef.current.value;
      const restore = recovered !== null && recovered.basePrimary === settings.primary && recovered.primary !== settings.primary;
      setData({ models, settings }); setSelection((restore ? recovered.primary : settings.primary) ?? ""); setUncertain(false);
      if (restore) setStatus("Recovered unsaved model choice.");
      else {
        if (recovered && recovered.basePrimary !== settings.primary && recovered.primary !== settings.primary) setStatus("The saved model changed elsewhere. Your earlier draft was not applied.");
        draftRef.current.clear();
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      const missing = error instanceof ApiError && error.code === "route_missing";
      setNotice({
        message: missing ? "Model selection is not available on this server yet. Your existing model setup and the other settings still work."
          : error instanceof ApiError ? error.message : "Couldn't load model choices. Your existing selection is unchanged.",
        action: { label: "Retry models", run: () => void load() },
      });
    } finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);

  useEffect(() => {
    void load();
    return () => { loadingRequest.current?.abort(); savingRequest.current?.abort(); };
  }, [load]);

  const saved = data?.settings.primary ?? "";
  const dirty = selection !== saved;
  const selectedModel = data?.models.find((model) => model.id === selection);
  const savedLabel = saved ? data?.models.find((model) => model.id === saved)?.label ?? saved : "Configured default";
  const unavailable = selection !== "" && selectedModel?.ready === false;
  const missingSelection = selection !== "" && !selectedModel;
  const unpriced = selectedModel?.costKind === "unpriced";
  const mode = data?.settings.mode ?? providerMode;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!data || !dirty || loading || savingRequest.current || uncertain || unavailable || missingSelection || unpriced) return;
    const controller = new AbortController();
    savingRequest.current = controller;
    setBusy(true); setNotice(null); setStatus("");
    const primary = selection || null;
    let sent = false;
    try {
      await setPrimaryModel(primary, controller.signal);
      sent = true;
      const settings = await getModelSettings(controller.signal);
      if (controller.signal.aborted) return;
      setData((previous) => previous ? { ...previous, settings } : previous);
      if (settings.primary !== primary) {
        setNotice({ message: "The saved model differs from your selection. Review the current saved model before trying again." });
        return;
      }
      draftRef.current.clear();
      setStatus(`Model saved: ${selectedModel?.label ?? "Configured default"}.`);
    } catch (error) {
      if (controller.signal.aborted) return;
      const ambiguous = sent || error instanceof ApiError && (error.code === "offline" || error.code === "model_save_unconfirmed" || error.status >= 500);
      setUncertain(ambiguous);
      setNotice({
        message: ambiguous ? "The change was sent, but the saved model could not be confirmed. Reload the saved model before making another change."
          : error instanceof ApiError ? error.message : "Couldn't save the model. Your selection is kept so you can try again.",
        action: { label: ambiguous ? "Reload saved model" : "Refresh models", run: () => void load() },
      });
    } finally {
      if (savingRequest.current === controller) savingRequest.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };

  return <section className="settings-section model-settings" aria-labelledby="settings-models">
    <h2 id="settings-models" tabIndex={-1}>Models</h2>
    <p className="section-intro">Choose the primary model for chat. Reply style is managed separately in Preferences.</p>
    {mode === "demo" && <p className="model-mode-note">Demo mode is on. Replies remain free placeholders; saving a selection does not turn live replies on.</p>}
    <Notice notice={notice} />
    {loading && <Loading label="Loading model choices…" />}
    {data && <>
      <div className="model-current" role="group" aria-label="Saved chat model">
        <span>Saved selection</span><strong>{savedLabel}</strong>
        <small>{saved ? "Primary chat model" : "Uses the server’s configured primary model"}</small>
      </div>
      {data.settings.effective && <div className="model-routing">
        <p>Configured model: {data.settings.effective.label}{data.settings.effective.ready === false ? " · unavailable" : ""}</p>
        {data.settings.serving && <p>Next chat call: <code>{data.settings.serving}</code></p>}
        {data.settings.effective.unavailableReason && <p>{data.settings.effective.unavailableReason}</p>}
        {data.settings.fallback && <p>Fallback: {data.settings.fallback.label}. Used if the configured model cannot be reached.</p>}
      </div>}
      <form className="settings-form model-form" noValidate onSubmit={(event) => void submit(event)}>
        <Field label="Primary chat model" hint="Choose Configured default to remove your model override.">
          <select value={selection} disabled={busy || loading || uncertain} onChange={(event) => {
            const next = event.target.value;
            setSelection(next); setStatus(""); setNotice(null);
            if (next === saved) draft.clear();
            else draft.setValue({ primary: next || null, basePrimary: data.settings.primary });
          }}>
            <option value="">Configured default</option>
            {missingSelection && <option value={selection} disabled>{selection} — no longer listed</option>}
            {data.models.map((model) => <option key={model.id} value={model.id} disabled={model.ready === false || model.costKind === "unpriced"}>
              {model.label}{model.provider ? ` · ${model.provider}` : ""}{model.ready === false ? " — unavailable" : model.costKind === "unpriced" ? " — price unavailable" : ""}{model.tools === false ? " · chat only" : ""}
            </option>)}
          </select>
        </Field>
        {selectedModel && <div className="model-detail">
          <span className="model-cost">{costLabel(selectedModel.costKind)}</span>
          <span>{selectedModel.ready === true ? "Provider ready" : selectedModel.ready === false ? "Provider unavailable" : "Provider readiness not reported"}</span>
          <code>{selectedModel.id}</code>
          {selectedModel.price && selectedModel.costKind === "priced" && <span>${selectedModel.price.input} input / ${selectedModel.price.output} output per million tokens</span>}
          {selectedModel.tools === false && <p>Chat only: this model cannot use notes, reminders, or other assistant tools.</p>}
        </div>}
        {missingSelection && <p className="muted">This model is no longer listed. Choose another model or restore the configured default.</p>}
        {unavailable && <p className="muted">{selectedModel?.unavailableReason ?? "This provider is unavailable. Configure it on the server or choose another model."}</p>}
        {unpriced && <p className="muted">Paid replies are unavailable until a price is configured. Choose a free or priced model.</p>}
        {!data.models.length && <p className="muted">No models are listed by this server. You can keep or restore its configured default.</p>}
        <div className="form-actions">
          <Button type="submit" variant="primary" busy={busy} disabled={!dirty || loading || uncertain || unavailable || missingSelection || unpriced}>Save model</Button>
          {dirty && <Button type="button" variant="outline" disabled={busy || loading || uncertain} onClick={() => { setSelection(saved); draft.clear(); setStatus(""); setNotice(null); }}>Discard changes</Button>}
          <span className="save-status" role="status">{status || (dirty ? "Unsaved changes" : "")}</span>
        </div>
      </form>
      {dirty && draft.status === "unavailable" && <p className="muted">This browser could not store your draft. Keep this page open until you save or discard the change.</p>}
      <p className="model-scope-note">Background and task-specific models are configured on the server. Your spending limits stay in place. <a href="#settings-spending">Manage spending</a></p>
      {data.settings.stages && <details className="model-stages"><summary>Background and task models</summary>
        <p>Background: {data.settings.stages.background?.label ?? "Not configured"}</p>
        <p>Light tasks: {data.settings.stages.light?.label ?? "Not configured"}</p>
        {Object.entries(data.settings.stages.policies).map(([policy, model]) => <p key={policy}>{policy.replace(/_/g, " ")}: {model?.label ?? "Not configured"}</p>)}
      </details>}
      {data.models.some((model) => model.ready === false) && <details className="model-stages"><summary>Why some models are unavailable</summary>
        <ul className="plain-list">{data.models.filter((model) => model.ready === false).map((model) => <li key={model.id}><strong>{model.label}</strong><p>{model.unavailableReason ?? "This provider is unavailable. Check its server configuration."}</p></li>)}</ul>
      </details>}
    </>}
  </section>;
}
