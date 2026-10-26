import { request } from "./client";

export type ConnectionState = "ok" | "problem" | "off" | "untested";
export interface Connection {
  key: string; label: string; state: ConnectionState; summary: string;
  last_ok_at: string | null; last_error_at: string | null; last_error: string | null;
  /** How to fix or set it up, shown when it isn't working. */
  fix: string | null; link: string | null; testable: boolean;
  tested?: { ok: boolean; error: string | null };
}
export interface Connections { mode: "demo" | "live"; problems: number; connections: Connection[] }

export const getConnections = (signal?: AbortSignal) => request<Connections>("GET", "/connections", undefined, signal);
/** Runs the connection's free check (nothing paid) and keeps the result. */
export const testConnection = (key: string) => request<Connection>("POST", `/connections/${encodeURIComponent(key)}/test`, {});
