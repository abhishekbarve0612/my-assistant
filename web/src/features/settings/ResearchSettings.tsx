import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, getResearchSettings, patchResearchSettings } from "../../api/client";
import type { ResearchMode, ResearchSettings as Settings } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

const MODES: { id: ResearchMode; label: string; description: string }[] = [
  { id: "auto", label: "Automatic", description: "The model's own web search when it has one, Brave otherwise." },
  { id: "provider", label: "Model's own search", description: "Only the model's built-in web search and page reading." },
  { id: "brave", label: "Brave", description: "Brave Search and the app's own page reader, at your price per search." },
  { id: "off", label: "Off", description: "No web research. Answers use your sources only." },
];
const PRICE = /^\d+(\.\d{1,2})?$/;

/** Price per 1,000 searches in USD, from millionths of a dollar per search. */
const perThousand = (micro: number | null) => (micro === null ? "" : (micro / 1000).toFixed(2));

/** Where web research comes from, and what a Brave search costs (V4 task I3). */
export function ResearchSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [price, setPrice] = useState("");
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setNotice(null);
    try {
      const loaded = await getResearchSettings();
      setSettings(loaded); setPrice(perThousand(loaded.brave_price_microusd));
    } catch (failure) {
      setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load research settings.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const save = async (changes: Partial<Pick<Settings, "mode" | "brave_price_microusd">>, done: string) => {
    setBusy(true); setNotice(null); setStatus("");
    try { setSettings(await patchResearchSettings(changes)); setStatus(done); } catch (failure) {
      setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't save. Nothing changed." });
    } finally { setBusy(false); }
  };

  const submitPrice = (event: FormEvent) => {
    event.preventDefault();
    if (!PRICE.test(price) || Number(price) > 100) { setError("USD per 1,000 searches, like 5.00."); return; }
    setError(undefined);
    void save({ brave_price_microusd: Math.round(Number(price) * 1000) }, "Price saved.");
  };

  if (notice && !settings) return <Notice notice={notice} />;
  if (!settings) return <Loading />;
  return <>
    <Notice notice={notice} />
    <ChoiceCards legend="Research uses" name="research-mode" options={MODES} value={settings.mode} disabled={busy} onChange={(mode) => void save({ mode }, "Saved.")} />
    {!settings.brave_configured && <p className="callout">Brave isn't set up: add ASSISTANT_BRAVE_API_KEY to .env and restart the app.</p>}
    {settings.brave_configured && !settings.brave_ready && <p className="callout">Brave is off until you enter its price, so a search is never treated as free.</p>}
    <form className="settings-form" onSubmit={submitPrice} noValidate>
      <Field label="Brave price per 1,000 searches (USD)" error={error} hint="From your Brave Search plan. Each search is charged against your spending limits.">
        <input inputMode="decimal" placeholder="5.00" value={price} onChange={(e) => { setPrice(e.target.value.trim()); setStatus(""); }} />
      </Field>
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Save price</Button><span className="save-status" role="status">{status}</span></div>
    </form>
  </>;
}
