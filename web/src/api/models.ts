import { request } from "./client";
import { ApiError } from "./errors";

export interface ModelOption {
  id: string;
  label: string;
  provider: string | null;
  ready: boolean | null;
  costKind: "free" | "priced" | "local" | "unpriced" | null;
  unavailableReason?: string | null;
  tools?: boolean | null;
  price?: { input: string; output: string } | null;
}

export interface ModelSettingsData {
  primary: string | null;
  mode?: "live" | "demo";
  defaultPrimary?: string | null;
  effective?: ModelOption | null;
  serving?: string | null;
  fallback?: ModelOption | null;
  stages?: { background: ModelOption | null; light: ModelOption | null; policies: Record<string, ModelOption | null> };
}

const object = (value: unknown): Record<string, unknown> | null =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;

function unreadable(): never {
  throw new ApiError({ code: "model_contract", message: "The model settings response could not be read. Update the app and server together, then retry." });
}

const optionalText = (value: unknown): string | null => typeof value === "string" && value.trim() ? value : null;
function modelOption(value: unknown): ModelOption {
  const item = object(value);
  if (!item || !optionalText(item.id)) return unreadable();
  const rawPrice = object(item.price);
  const amount = (value: unknown): value is string => typeof value === "string" && !!value.trim() && Number.isFinite(Number(value)) && Number(value) >= 0;
  const price = rawPrice && amount(rawPrice.input_usd_per_mtok) && amount(rawPrice.output_usd_per_mtok)
    ? { input: rawPrice.input_usd_per_mtok, output: rawPrice.output_usd_per_mtok } : null;
  const legacy = item.cost_kind;
  const costKind = item.tier === "free" ? item.local === true ? "local" : "free"
    : item.tier === "premium" ? price ? "priced" : "unpriced"
      : legacy === "free" || legacy === "priced" || legacy === "local" ? legacy : null;
  return {
    id: item.id as string, label: optionalText(item.label) ?? item.id as string,
    provider: optionalText(item.provider_name) ?? optionalText(item.provider),
    ready: typeof item.available === "boolean" ? item.available : typeof item.ready === "boolean" ? item.ready : null,
    costKind, price, unavailableReason: optionalText(item.unavailable_reason),
    tools: typeof item.tools === "boolean" ? item.tools : null,
  };
}
const named = (value: unknown) => value == null ? null : modelOption(value);

/** Normalizes the synced models.md contract. Earlier flat snapshots remain readable. */
export async function getModelCatalog(signal?: AbortSignal): Promise<ModelOption[]> {
  const data = await request<unknown>("GET", "/models", undefined, signal);
  const envelope = object(data);
  const entries = Array.isArray(data) ? data : envelope?.items ?? envelope?.models;
  if (!Array.isArray(entries)) return unreadable();
  const identities = new Set<string>();
  return entries.map((entry: unknown) => {
    const item = modelOption(entry);
    if (identities.has(item.id)) return unreadable();
    identities.add(item.id);
    return item;
  });
}

export async function getModelSettings(signal?: AbortSignal): Promise<ModelSettingsData> {
  const data = object(await request<unknown>("GET", "/settings/model", undefined, signal));
  if (!data) return unreadable();
  const primary = object(data.primary);
  if (!primary) {
    if (!(data.primary === null || optionalText(data.primary))) return unreadable();
    return { primary: data.primary as string | null };
  }
  if (!(primary.chosen === null || optionalText(primary.chosen))) return unreadable();
  const stages = object(data.stages);
  const policies = object(stages?.policies);
  return {
    primary: primary.chosen as string | null,
    mode: data.mode === "live" || data.mode === "demo" ? data.mode : undefined,
    defaultPrimary: optionalText(primary.default), effective: named(primary.model),
    serving: optionalText(primary.serving), fallback: named(primary.fallback),
    stages: stages ? { background: named(stages.background), light: named(stages.light), policies: Object.fromEntries(Object.entries(policies ?? {}).map(([key, model]) => [key, named(model)])) } : undefined,
  };
}

/** The backend handoff specifies this absolute PUT body. No extra connection/model call. */
export async function setPrimaryModel(primary: string | null, signal?: AbortSignal): Promise<void> {
  try {
    await request<unknown>("PUT", "/settings/model", { primary }, signal);
  } catch (error) {
    if (error instanceof SyntaxError) throw new ApiError({ code: "model_save_unconfirmed", message: "The server's save response could not be read." });
    throw error;
  }
}
