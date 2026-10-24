import { request, requestFile } from "./client";
import { ApiError } from "./errors";

export interface ModelCost { model: string; calls: number; cost_usd: string }
export interface DailyCost extends ModelCost {
  day: string; tier: string; failed_calls: number; unpriced_calls: number;
  input_tokens: number; output_tokens: number; cache_read_tokens: number; cache_write_tokens: number;
}
export interface CostReport { days: number; total_usd: string; by_model: ModelCost[]; lines: DailyCost[] }

const object = (value: unknown): Record<string, unknown> | null => value !== null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
const count = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const text = (value: unknown): value is string => typeof value === "string" && !!value.trim();
const dollars = (value: unknown): value is string => typeof value === "string" && /^\d+(\.\d{1,6})?$/.test(value);
function invalid(): never { throw new ApiError({ code: "cost_contract", message: "The cost report could not be read. Update the app and server together, then retry." }); }
function modelCost(value: unknown): ModelCost {
  const row = object(value);
  if (!row || !text(row.model) || !count(row.calls) || !dollars(row.cost_usd)) return invalid();
  return { model: row.model, calls: row.calls, cost_usd: row.cost_usd };
}

export async function getCostReport(days: number, signal?: AbortSignal): Promise<CostReport> {
  const data = object(await request<unknown>("GET", `/usage/costs?days=${days}`, undefined, signal));
  if (!data || data.days !== days || !dollars(data.total_usd) || !Array.isArray(data.by_model) || !Array.isArray(data.lines)) return invalid();
  const lines = data.lines.map((value): DailyCost => {
    const row = object(value);
    if (!row || !text(row.day) || !/^\d{4}-\d{2}-\d{2}$/.test(row.day) || !Number.isFinite(Date.parse(`${row.day}T00:00:00Z`)) || new Date(`${row.day}T00:00:00Z`).toISOString().slice(0, 10) !== row.day
      || !text(row.tier) || !count(row.failed_calls) || !count(row.unpriced_calls) || !count(row.input_tokens) || !count(row.output_tokens)
      || !count(row.cache_read_tokens) || !count(row.cache_write_tokens)) return invalid();
    const base = modelCost(row);
    if (row.failed_calls > base.calls || row.unpriced_calls > base.calls) return invalid();
    return { ...base, day: row.day, tier: row.tier, failed_calls: row.failed_calls, unpriced_calls: row.unpriced_calls,
      input_tokens: row.input_tokens, output_tokens: row.output_tokens, cache_read_tokens: row.cache_read_tokens, cache_write_tokens: row.cache_write_tokens };
  });
  return { days, total_usd: data.total_usd, by_model: data.by_model.map(modelCost), lines };
}

export const getCostCsv = (days: number, signal?: AbortSignal) => requestFile(`/usage/costs?days=${days}&format=csv`, "text/csv", signal);

/** Preserve microdollar precision; a small recorded charge must never look free. */
export function costDollars(value: string): string {
  const [whole, fraction = ""] = value.split(".");
  return `$${whole}.${fraction.replace(/0+$/, "").padEnd(2, "0")}`;
}
