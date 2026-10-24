import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, getResearchSettings, patchResearchSettings } from "../../api/client";
import type { ResearchMode, ResearchSettings as Settings, SearchEngine } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";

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
interface PriceDraft { base: number | null; value: string }
const validDraft = (value: unknown): value is PriceDraft | null => value === null || !!value && typeof value === "object" && "base" in value && "value" in value
  && (value.base === null || typeof value.base === "number" && Number.isSafeInteger(value.base) && value.base >= 0) && typeof value.value === "string";

/** Price per 1,000 searches in USD, from millionths of a dollar per search. */
const perThousand = (micro: number | null) => (micro === null ? "" : (micro / 1000).toFixed(2));

/** Where web research comes from, and what a paid search costs (V4 task I3). */
export function ResearchSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [uncertain, setUncertain] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const locked = busy || loading || uncertain;

  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setNotice(null); setLoading(true); setStatus("");
    try { const found = await getResearchSettings(controller.signal); if (!controller.signal.aborted) { setSettings(found); setUncertain(false); } } catch (failure) {
      if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load research settings.", action: { label: "Reload research settings", run: () => void load() } });
    } finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);

  const save = async (changes: Changes, done: string) => {
    if (writer.current || locked) return null;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setNotice(null); setStatus("");
    try {
      const saved = await patchResearchSettings(changes, controller.signal);
      if (controller.signal.aborted) return null;
      setSettings(saved); setStatus(done); return saved;
    } catch (failure) {
      if (!controller.signal.aborted) {
        const ambiguous = !(failure instanceof ApiError) || failure.code === "offline" || failure.status >= 500;
        setUncertain(ambiguous);
        setNotice({ message: ambiguous ? "Couldn't confirm research settings were saved. Your price draft is kept. Reload research settings before another change." : failure.message,
          action: ambiguous ? { label: "Reload research settings", run: () => void load() } : undefined });
      }
      return null;
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  if (notice && !settings) return <Notice notice={notice} />;
  if (!settings) return <Loading />;
  return <>
    <Notice notice={notice} />
    {loading && <Loading label="Loading research settings…" />}
    <ChoiceCards legend="Research uses" name="research-mode" options={MODES} value={settings.mode} disabled={locked} onChange={(mode) => void save({ mode }, "Saved.")} />
    {!settings.search_ready && <p className="callout">The app's search is off until one engine below is ready.</p>}
    <ul className="engine-list" aria-label="Search engines, cheapest first">
      {settings.engines.map((engine) => <EngineRow key={engine.name} engine={engine} busy={busy} disabled={locked} save={save} />)}
    </ul>
    <span className="save-status" role="status">{status}</span>
  </>;
}

function EngineRow({ engine, busy, disabled, save }: { engine: SearchEngine; busy: boolean; disabled: boolean; save: (changes: Changes, done: string) => Promise<Settings | null> }) {
  const info = ENGINES[engine.name];
  const draft = useStoredDraft<PriceDraft | null>(`settings:search-price:${engine.name}`, null, validDraft);
  const [price, setPrice] = useState(() => draft.value?.base === engine.price_microusd ? draft.value.value : perThousand(engine.free ? null : engine.price_microusd));
  const [error, setError] = useState<string>();
  const [feedback, setFeedback] = useState("");
  const priceInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!draft.value) return;
    if (PRICE.test(draft.value.value) && Math.round(Number(draft.value.value) * 1000) === engine.price_microusd) { draft.clear(); setPrice(perThousand(engine.price_microusd)); }
    else if (draft.value.base !== engine.price_microusd) {
      draft.clear(); setPrice(perThousand(engine.price_microusd)); setFeedback(`${info.label} price changed elsewhere. Your earlier draft was not applied.`);
    }
  }, [engine.price_microusd]);
  const state = !engine.configured ? "Not set up" : engine.ready ? (engine.free ? "Ready, free" : "Ready") : "Needs a price";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (disabled) return;
    if (!PRICE.test(price) || Number(price) > 100) { setError("USD per 1,000 searches, like 5.00."); priceInput.current?.focus(); return; }
    setError(undefined);
    const saved = await save({ [`${engine.name}_price_microusd`]: Math.round(Number(price) * 1000) } as Changes, `${info.label} price saved.`);
    if (saved) { draft.clear(); setPrice(perThousand(saved.engines.find((row) => row.name === engine.name)?.price_microusd ?? null)); setFeedback(""); }
  };

  return <li className="engine-row">
    <p><strong>{info.label}</strong> <span className="engine-state">{state}</span><br /><span className="muted">{info.about}</span></p>
    {!engine.configured && <p className="callout">{info.label} isn't set up: add {info.env} to .env and restart the app.</p>}
    {engine.configured && !engine.ready && <p className="callout">{info.label} is skipped until you enter its price, so a search is never treated as free.</p>}
    {!engine.free && <form className="settings-form" onSubmit={(event) => void submit(event)} noValidate>
      <Field label={`${info.label} price per 1,000 searches (USD)`} error={error} hint="Each search is charged against your spending limits.">
        <input ref={priceInput} disabled={disabled} inputMode="decimal" placeholder={engine.name === "tavily" ? "0.00" : "5.00"} value={price} onChange={(e) => {
          const value = e.target.value.trim(); setError(undefined); setFeedback(""); setPrice(value);
          if (value === perThousand(engine.price_microusd)) draft.clear(); else draft.setValue({ base: engine.price_microusd, value });
        }} />
      </Field>
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={disabled}>Save {info.label} price</Button>
        {draft.value && <Button disabled={disabled} onClick={() => { setPrice(perThousand(engine.price_microusd)); draft.clear(); setError(undefined); setFeedback(""); }}>Discard {info.label} price changes</Button>}
      </div>
      {draft.value && <p className="muted">{draft.status === "unavailable" ? "This browser could not store the price draft. Save or discard it before leaving." : draft.recovered ? "Recovered your unsaved price. Save to apply it." : "Price draft saved on this device."}</p>}
      <p className="save-status" role="status">{feedback}</p>
    </form>}
  </li>;
}
