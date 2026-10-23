import { request } from "./client";
import { ApiError } from "./errors";

export interface ModelOption {
  id: string;
  label: string;
  provider: string | null;
  ready: boolean | null;
  costKind: "free" | "priced" | "local" | null;
}

export interface ModelSettingsData { primary: string | null }

const object = (value: unknown): Record<string, unknown> | null =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;

function unreadable(): never {
  throw new ApiError({ code: "model_contract", message: "The model settings response could not be read. Update the app and server together, then retry." });
}

/** Isolated compatibility boundary until the backend's detailed contract is synced locally.
 * Unknown readiness/pricing stays unknown; malformed catalogs never become empty catalogs.
 */
export async function getModelCatalog(signal?: AbortSignal): Promise<ModelOption[]> {
  const data = await request<unknown>("GET", "/models", undefined, signal);
  const envelope = object(data);
  const entries = Array.isArray(data) ? data : envelope?.items ?? envelope?.models;
  if (!Array.isArray(entries)) return unreadable();
  const identities = new Set<string>();
  return entries.map((entry: unknown) => {
    const item = object(entry);
    if (!item || typeof item.id !== "string" || !item.id.trim() || identities.has(item.id)) return unreadable();
    identities.add(item.id);
    const cost = item.cost_kind;
    return {
      id: item.id,
      label: typeof item.label === "string" && item.label.trim() ? item.label : item.id,
      provider: typeof item.provider === "string" && item.provider.trim() ? item.provider : null,
      ready: typeof item.ready === "boolean" ? item.ready : typeof item.available === "boolean" ? item.available : null,
      costKind: cost === "free" || cost === "priced" || cost === "local" ? cost : null,
    };
  });
}

export async function getModelSettings(signal?: AbortSignal): Promise<ModelSettingsData> {
  const data = object(await request<unknown>("GET", "/settings/model", undefined, signal));
  if (!data || !(data.primary === null || typeof data.primary === "string" && data.primary.trim())) return unreadable();
  return { primary: data.primary as string | null };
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
