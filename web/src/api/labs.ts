import { request } from "./client";
export interface LabParam { key: string; label: string; minimum: number; maximum: number; default: number; step: number; unit: string; help: string; integer: boolean }
export interface Lab { id: string; title: string; topic: string; summary: string; assumptions: string[]; params: LabParam[]; presets: Record<string, Record<string, number>>; predictable: string[]; outputs?: Record<string, { label: string; unit: string; type: "number" | "boolean" }> }
export interface LabInput { params: Record<string, number>; workspace_id: string; request_id: string; prediction?: { output: string; value: number } }
export interface LabRun {
  id: string; lab_id: string; title: string; workspace_id: string | null; params: Record<string, number>;
  outputs: { key: string; label: string; value: number | boolean | null; unit: string; note: string }[]; verdicts: string[];
  prediction: { output: string; label: string; value: number | boolean; actual: number | boolean | null; verdict: "right" | "close" | "off"; attempt_id: string | null } | null;
  table: string | null; created_at: string; demo?: boolean;
}
export const listLabs = async (signal?: AbortSignal) => (await request<{ items: Lab[] }>("GET", "/labs", undefined, signal)).items;
export const getLab = (id: string, signal?: AbortSignal) => request<Lab>("GET", `/labs/${encodeURIComponent(id)}`, undefined, signal);
export const listLabRuns = async (labId?: string, signal?: AbortSignal) => (await request<{ items: LabRun[] }>("GET", `/labs/runs?${new URLSearchParams({ limit: "200", ...(labId ? { lab_id: labId } : {}) })}`, undefined, signal)).items;
// Receipts permit an explicit retry of the original payload; the transport never runs it twice automatically.
export const runLab = (id: string, input: LabInput, signal?: AbortSignal) => request<LabRun>("POST", `/labs/${encodeURIComponent(id)}/run`, input, signal, { replay: false });
