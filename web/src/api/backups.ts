import { request } from "./client";

/** Nightly backups: made by the worker once a day after `hour`, newest `keep` kept. */
export interface Backups {
  enabled: boolean; folder: string | null; hour: number; keep: number; count: number;
  last_at: string | null; last_file: string | null; last_size: number | null;
  last_error: string | null; last_error_at: string | null;
}

export const getBackups = (signal?: AbortSignal) => request<Backups>("GET", "/maintenance/backups", undefined, signal);
/** Makes a backup now, the same way the nightly one is made. */
export const backUpNow = () => request<Backups>("POST", "/maintenance/backups", {});
