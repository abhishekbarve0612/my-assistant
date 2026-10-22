/** Usage and cost types shared with the backend. Adapted from Chatty's api.ts. */

export type CostStatus = "exact" | "partial" | "unpriced" | "demo" | "unknown";

/** What one model call cost. usd is a lower bound when status is "partial". */
export interface Cost {
  call_id?: number;
  status: CostStatus;
  usd: number | null;
  model: string | null;
  input_tokens: number;
  cache_write_tokens: number;
  cache_read_tokens: number;
  output_tokens: number | null;
  parts_usd: Partial<Record<"input" | "cache_write" | "cache_read" | "output", number>>;
  uncached_usd?: number | null;
}

export interface SpendTotal {
  key?: string | null;
  label?: string;
  calls: number;
  usd: number;
  uncached_usd: number;
  /** Calls whose cost is a lower bound or unknown. */
  incomplete: number;
  input_tokens: number;
  cache_write_tokens: number;
  cache_read_tokens: number;
  output_tokens: number;
  completed?: number;
  stopped?: number;
  failed?: number;
  saved_usd?: number;
  avg_duration_ms?: number | null;
  first_at?: string | null;
  last_at?: string | null;
}
