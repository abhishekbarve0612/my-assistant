import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, getResearchSettings, patchResearchSettings } from "../../api/client";
import type { ResearchMode, ResearchSettings as Settings, SearchEngine } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

const MODES: { id: ResearchMode; label: string; description: string }[] = [
  { id: "auto", label: "Automatic", description: "The model's own web search when it has one, the app's search otherwise." },
  { id: "provider", label: "Model's own search", description: "Only the model's built-in web search and page reading." },
  { id: "search", label: "App's search", description: "SearXNG, Tavily or Brave (cheapest first) and the app's own page reader." },
  { id: "off", label: "Off", description: "No web research. Answers use your sources only." },
];
const ENGINES: Record<SearchEngine["name"], { label: string; env: string; about: string }> = {
  searxng: { label: "SearXNG", env: "ASSISTANT_SEARXNG_URL", about: "Free search server on your Mac." },
  tavily: { label: "Tavily", env: "ASSISTANT_TAVILY_API_KEY", about: "1,000 free searches a month; enter 0.00 while you stay within them." },
  brave: { label: "Brave", env: "ASSISTANT_BRAVE_API_KEY", about: "From your Brave Search plan." },
};
const PRICE = /^\d+(\.\d{1,2})?$/;
type PriceKey = "brave_price_microusd" | "tavily_price_microusd";
type Changes = Partial<Pick<Settings, "mode" | PriceKey>>;

/** Price per 1,000 searches in USD, from millionths of a dollar per search. */
const perThousand = (micro: number | null) => (micro === null ? "" : (micro / 1000).toFixed(2));

/** Where web research comes from, and what a paid search costs (V4 task I3). */
export function ResearchSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setNotice(null);
    try { setSettings(await getResearchSettings()); } catch (failure) {
      setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load research settings.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const save = async (changes: Changes, done: string) => {
    setBusy(true); setNotice(null); setStatus("");
    try { setSettings(await patchResearchSettings(changes)); setStatus(done); } catch (failure) {
      setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't save. Nothing changed." });
    } finally { setBusy(false); }
  };

  if (notice && !settings) return <Notice notice={notice} />;
  if (!settings) return <Loading />;
  return <>
    <Notice notice={notice} />
    <ChoiceCards legend="Research uses" name="research-mode" options={MODES} value={settings.mode} disabled={busy} onChange={(mode) => void save({ mode }, "Saved.")} />
    {!settings.search_ready && <p className="callout">The app's search is off until one engine below is ready.</p>}
    <ul className="engine-list" aria-label="Search engines, cheapest first">
      {settings.engines.map((engine) => <EngineRow key={engine.name} engine={engine} busy={busy} save={save} />)}
    </ul>
    <span className="save-status" role="status">{status}</span>
  </>;
}

function EngineRow({ engine, busy, save }: { engine: SearchEngine; busy: boolean; save: (changes: Changes, done: string) => Promise<void> }) {
  const info = ENGINES[engine.name];
  const [price, setPrice] = useState(perThousand(engine.free ? null : engine.price_microusd));
  const [error, setError] = useState<string>();
  const state = !engine.configured ? "Not set up" : engine.ready ? (engine.free ? "Ready, free" : "Ready") : "Needs a price";

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!PRICE.test(price) || Number(price) > 100) { setError("USD per 1,000 searches, like 5.00."); return; }
    setError(undefined);
    void save({ [`${engine.name}_price_microusd`]: Math.round(Number(price) * 1000) } as Changes, `${info.label} price saved.`);
  };

  return <li className="engine-row">
    <p><strong>{info.label}</strong> <span className="engine-state">{state}</span><br /><span className="muted">{info.about}</span></p>
    {!engine.configured && <p className="callout">{info.label} isn't set up: add {info.env} to .env and restart the app.</p>}
    {engine.configured && !engine.ready && <p className="callout">{info.label} is skipped until you enter its price, so a search is never treated as free.</p>}
    {!engine.free && <form className="settings-form" onSubmit={submit} noValidate>
      <Field label={`${info.label} price per 1,000 searches (USD)`} error={error} hint="Each search is charged against your spending limits.">
        <input inputMode="decimal" placeholder={engine.name === "tavily" ? "0.00" : "5.00"} value={price} onChange={(e) => setPrice(e.target.value.trim())} />
      </Field>
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Save {info.label} price</Button></div>
    </form>}
  </li>;
}
