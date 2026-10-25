import { request } from "./client";
import type { MemoryRecord } from "./mentorTypes";

export const RECORDS_CHANGED = "assistant:records-changed";
export const recordsChanged = () => window.dispatchEvent(new Event(RECORDS_CHANGED));
export interface MemoryProposal {
  id: string; workspace_id: string | null; kind: string; text: string; personal: boolean;
  origin: "conversation" | "session"; thread_id: string | null; state: "proposed"; created_at: string;
}
export const listMemoryProposals = (signal?: AbortSignal) => request<{ items: MemoryProposal[] }>("GET", "/memory-proposals", undefined, signal).then((r) => r.items);
export const decideMemoryProposal = (id: string, action: "accept" | "dismiss", requestId: string, text?: string, signal?: AbortSignal) =>
  request<MemoryRecord | { id: string; state: string }>("POST", `/memory-proposals/${encodeURIComponent(id)}/${action}`, { request_id: requestId, ...(text === undefined ? {} : { text }) }, signal, { replay: false });
