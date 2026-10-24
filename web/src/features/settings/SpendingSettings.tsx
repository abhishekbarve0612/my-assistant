import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, getBudgets, getUsage, newRequestId, patchBudgets } from "../../api/client";
import type { Budgets, UsageDay } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
const loadUsageTraces = () => import("./UsageTraces");
const loadCostHistory = () => import("./CostHistory");
const USD = /^\d{1,6}(\.\d{1,6})?$/;
interface LimitForm { session: string; day: string }
interface LimitDraft { base: Budgets; value: LimitForm; requestId: string }
const validBudgets = (value: unknown): value is Budgets => !!value && typeof value === "object" && "session_limit_usd" in value && "day_limit_usd" in value
  && [value.session_limit_usd, value.day_limit_usd].every((amount) => amount === null || typeof amount === "string" && USD.test(amount));
const validLimitsDraft = (value: unknown): value is LimitDraft | null => value === null || !!value && typeof value === "object" && "base" in value && "value" in value && "requestId" in value
  && validBudgets(value.base) && !!value.value && typeof value.value === "object" && "session" in value.value && typeof value.value.session === "string"
  && "day" in value.value && typeof value.value.day === "string" && typeof value.requestId === "string" && !!value.requestId;
const limitsForm = (budgets: Budgets): LimitForm => ({ session: budgets.session_limit_usd ?? "", day: budgets.day_limit_usd ?? "" });
const sameLimits = (a: Budgets, b: Budgets) => (["session_limit_usd", "day_limit_usd"] as const).every((key) => a[key] === null || b[key] === null ? a[key] === b[key] : Number(a[key]) === Number(b[key]));
const formLimits = (form: LimitForm): Budgets => ({ session_limit_usd: form.session || null, day_limit_usd: form.day || null });

export function SpendingSettings() {
  const [budgets, setBudgets] = useState<Budgets | null>(null);
  const [usage, setUsage] = useState<UsageDay | null>(null);
  const [form, setForm] = useState<LimitForm>({ session: "", day: "" });
  const [errors, setErrors] = useState<{ session?: string; day?: string }>({});
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [usageNotice, setUsageNotice] = useState<NoticeState | null>(null);
  const [usageLoading, setUsageLoading] = useState(true);
  const usageGeneration = useRef(0);
  const sessionInput = useRef<HTMLInputElement>(null);
  const dayInput = useRef<HTMLInputElement>(null);
  const [validationFocus, setValidationFocus] = useState<{ field: "session" | "day" } | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingLimits, setLoadingLimits] = useState(true);
  const [uncertain, setUncertain] = useState(false);
  const [requestId, setRequestId] = useState(newRequestId);
  const draft = useStoredDraft<LimitDraft | null>("settings:spending-limits", null, validLimitsDraft);
  const draftRef = useRef(draft); draftRef.current = draft;
  const limitReader = useRef<AbortController | null>(null);
  const limitWriter = useRef<AbortController | null>(null);

  const refreshUsage = useCallback(async () => {
    const token = ++usageGeneration.current;
    setUsageLoading(true); setUsageNotice(null);
    try {
      const today = await getUsage();
      if (token === usageGeneration.current) setUsage(today);
    } catch {
      if (token === usageGeneration.current) setUsageNotice({ message: "Couldn't refresh today's spending. Retry to see current amounts.", action: { label: "Retry spending", run: () => void refreshUsage() } });
    } finally { if (token === usageGeneration.current) setUsageLoading(false); }
  }, []);

  const load = useCallback(async () => {
    limitReader.current?.abort();
    const controller = new AbortController(); limitReader.current = controller;
    setNotice(null); setLoadingLimits(true);
    void refreshUsage();
    try {
      const limits = await getBudgets(controller.signal);
      if (controller.signal.aborted) return;
      if (!validBudgets(limits)) throw new Error("Invalid spending response");
      const recovered = draftRef.current.value;
      let initial = limitsForm(limits);
      if (recovered && sameLimits(formLimits(recovered.value), limits)) {
        draftRef.current.clear(); setStatus("Saved limits match your choices.");
      } else if (recovered && sameLimits(recovered.base, limits)) {
        initial = recovered.value; setRequestId(recovered.requestId); setStatus("Recovered unsaved spending limits.");
      } else {
        draftRef.current.clear();
        if (recovered) setStatus("Spending limits changed elsewhere. Your earlier draft was not applied.");
      }
      setBudgets(limits);
      setForm(initial); setUncertain(false); setErrors({});
    } catch (error) {
      if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load spending limits.", action: { label: "Reload saved limits", run: () => void load() } });
    } finally { if (!controller.signal.aborted) setLoadingLimits(false); }
  }, [refreshUsage]);
  useEffect(() => { void load(); return () => { ++usageGeneration.current; limitReader.current?.abort(); limitWriter.current?.abort(); }; }, [load]);
  useEffect(() => {
    if (validationFocus?.field === "session") sessionInput.current?.focus();
    else if (validationFocus?.field === "day") dayInput.current?.focus();
  }, [validationFocus]);

  const edit = (key: "session" | "day", value: string) => {
    if (!budgets || limitWriter.current || loadingLimits || uncertain) return;
    const next = { ...form, [key]: value }, nextRequest = newRequestId();
    setForm(next); setRequestId(nextRequest); setStatus(""); setNotice(null);
    if (sameLimits(formLimits(next), budgets)) draft.clear(); else draft.setValue({ base: budgets, value: next, requestId: nextRequest });
    setErrors((previous) => { const next = { ...previous }; delete next[key]; return next; });
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next: typeof errors = {};
    for (const key of ["session", "day"] as const) {
      if (!USD.test(form[key]) || Number(form[key]) <= 0) next[key] = "An amount in USD above zero, like 0.50.";
    }
    setErrors(next);
    setValidationFocus(next.session ? { field: "session" } : next.day ? { field: "day" } : null);
    if (Object.keys(next).length || limitWriter.current || loadingLimits || uncertain) return;
    const controller = new AbortController(); limitWriter.current = controller;
    setBusy(true); setNotice(null);
    try {
      await patchBudgets({ session_limit_usd: form.session, day_limit_usd: form.day }, requestId, controller.signal);
      const limits = await getBudgets(controller.signal);
      if (controller.signal.aborted) return;
      if (!validBudgets(limits) || !sameLimits(limits, formLimits(form))) throw new Error("Spending read-back did not match");
      setBudgets(limits);
      setForm(limitsForm(limits)); draftRef.current.clear();
      setRequestId(newRequestId());
      setStatus("Limits saved.");
      await refreshUsage();
    } catch (error) {
      if (controller.signal.aborted) return;
      const ambiguous = !(error instanceof ApiError) || error.code === "offline" || error.status >= 500;
      setUncertain(ambiguous);
      setNotice({ message: ambiguous ? "Couldn't confirm the limits were saved. Your entered values are kept. Reload saved limits before another change." : error.message,
        action: ambiguous ? { label: "Reload saved limits", run: () => void load() } : undefined });
    } finally { limitWriter.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <>
    <Notice notice={notice} />
    {loadingLimits && <Loading label="Loading spending limits…" />}
    {budgets && <form className="settings-form" onSubmit={submit} noValidate>
      {!budgets.day_limit_usd && <p className="callout">No spending limit is set, so paid replies are off.</p>}
      <div className="field-row">
        <Field label="Per study session (USD)" error={errors.session} hint="A session ends after 30 idle minutes.">
          <input ref={sessionInput} inputMode="decimal" placeholder="0.50" value={form.session} disabled={busy || loadingLimits || uncertain} onChange={(e) => edit("session", e.target.value.trim())} />
        </Field>
        <Field label="Per day (USD)" error={errors.day} hint="Resets at local midnight.">
          <input ref={dayInput} inputMode="decimal" placeholder="1.00" value={form.day} disabled={busy || loadingLimits || uncertain} onChange={(e) => edit("day", e.target.value.trim())} />
        </Field>
      </div>
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={loadingLimits || uncertain}>Save limits</Button>
        {!sameLimits(formLimits(form), budgets) && <Button variant="outline" disabled={busy || loadingLimits || uncertain} onClick={() => { setForm(limitsForm(budgets)); draft.clear(); setErrors({}); setNotice(null); setStatus(""); setRequestId(newRequestId()); }}>Discard limit changes</Button>}
        <span className="save-status" role="status">{status}</span></div>
      {draft.value && draft.status === "unavailable" && <p className="muted">This browser could not store your spending draft. Save or discard it before leaving.</p>}
    </form>}
    <Notice notice={usageNotice} />
    {usageLoading && <Loading label="Loading today's spending…" />}
    {usage && usageNotice && <p className="muted">Showing the last loaded spending amounts.</p>}
    {usage && <dl className="usage-facts" aria-label={usageNotice ? "Last loaded spending" : "Today's spending"}>
      <div><dt>Spent today</dt><dd>${usage.committed_usd}</dd></div>
      <div><dt>Held for running work</dt><dd>${usage.held_usd}</dd></div>
      {usage.missing_usage_count > 0 && <div><dt>Not fully reported</dt><dd>{usage.missing_usage_count} call{usage.missing_usage_count === 1 ? "" : "s"}</dd></div>}
      <div><dt>Prices as of</dt><dd><a href={usage.price_source} target="_blank" rel="noreferrer">{usage.price_as_of}</a></dd></div>
    </dl>}
    {!!usage?.discrepancies.length && <Notice notice={{ message: `A provider reported more usage than was reserved (${usage.discrepancies.map((d) => `$${d.overage_usd}`).join(", ")}). Paid calls are paused until this is reviewed.` }} />}
    <DeferredPanel name="cost history" load={loadCostHistory}>{({ CostHistory }) => <CostHistory />}</DeferredPanel>
    <DeferredPanel name="usage details" load={loadUsageTraces}>{({ UsageTraces }) => <UsageTraces />}</DeferredPanel>
  </>;
}

