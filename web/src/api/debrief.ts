import { ApiError, request } from "./client";
export interface EvidenceRef { kind: string; id: string }
export interface DebriefSettingsData { enabled: boolean; write_after: string; tone: "gentle" | "direct" | "blunt"; max_tasks: number; telegram: boolean }
export interface DebriefTask {
  key: string; finding_key: string; kind: "resolve" | "retry" | "repair" | "recall" | "recall_item" | "lab" | "practise" | "reread" | "worked";
  main: boolean; title: string; reason: string; minutes: number; finish_condition: string;
  smaller_version: string | null; smaller_minutes: number | null; refs: EvidenceRef[];
  workspace_id: string | null; goal_id: string | null; state: "planned" | "card_only" | "not_now";
  action_id?: string | null; action_state?: string | null;
}
export interface Debrief {
  id: string; local_date: string; covers_date: string; revision: number; origin: "schedule" | "owner";
  state: "writing" | "ready" | "skipped" | "dismissed"; wording: "model" | "template" | null; tone: DebriefSettingsData["tone"];
  counts: { records?: number; items?: number; sources?: string[] };
  went_well: { id: string; ref: EvidenceRef; text: string; quote: string }[];
  noticed: { key: string; kind: "repeat" | "weak" | "slipping"; text: string; refs: EvidenceRef[] }[];
  better: { key: string; text: string; refs: EvidenceRef[] } | null;
  tasks: DebriefTask[]; note: string | null; reason: string | null; created_at: string; updated_at: string;
}
export interface DebriefSummary {
  id: string; local_date: string; covers_date: string; origin: Debrief["origin"]; state: Debrief["state"];
  went_well: number; noticed: number; tasks: number; first_line: string;
}
export interface EvidenceEntry {
  ref: EvidenceRef; at: string; day: string; workspace_id: string; source: string; topic: string; topic_key: string;
  polarity: "mistake" | "strength"; categories: string[]; item: string; label: string; quote: string; note: string;
  note_id?: string | null; review_id?: string | null; session_id?: string | null;
}
export type DebriefFeedbackKind = "not_right" | "not_now" | "too_much" | "too_soft" | "too_harsh";
const write = <T,>(method: "POST" | "PUT", path: string, body: unknown, signal?: AbortSignal) => request<T>(method, path, body, signal, { replay: false });
const path = (id: string) => `/debriefs/${encodeURIComponent(id)}`;
export const getTodayDebrief = async (signal?: AbortSignal) => (await request<{ debrief: Debrief | null }>("GET", "/debriefs/today", undefined, signal)).debrief;
export const getDebrief = (id: string, signal?: AbortSignal) => request<Debrief>("GET", path(id), undefined, signal);
export const listDebriefs = async (signal?: AbortSignal) => (await request<{ items: DebriefSummary[] }>("GET", "/debriefs?limit=30", undefined, signal)).items;
export const getDebriefSettings = (signal?: AbortSignal) => request<DebriefSettingsData>("GET", "/debriefs/settings", undefined, signal);
export const saveDebriefSettings = (patch: Partial<DebriefSettingsData>, signal?: AbortSignal) => write<DebriefSettingsData>("PUT", "/debriefs/settings", patch, signal);
export const debriefFeedback = (id: string, kind: DebriefFeedbackKind, target?: string, signal?: AbortSignal) => write<Debrief>("POST", `${path(id)}/feedback`, { kind, ...(target ? { target } : {}) }, signal);
export const dismissDebrief = (id: string, signal?: AbortSignal) => write<Debrief>("POST", `${path(id)}/dismiss`, {}, signal);
export const runDebrief = (signal?: AbortSignal) => write<Debrief>("POST", "/debriefs/run", {}, signal);
const EXACT_EVIDENCE = new Set(["interview_score", "dsa_event", "review_mark", "lab_run"]);
export const listDebriefEvidence = async (signal?: AbortSignal, refs?: EvidenceRef[]) => {
  let recent: Promise<EvidenceEntry[]> | undefined;
  const legacy = () => recent ??= request<{items: EvidenceEntry[]}>("GET", "/evidence?days=90", undefined, signal).then(r => r.items);
  if (!refs) return legacy();
  const unique = Array.from(new Map(refs.map(ref => [`${ref.kind}:${ref.id}`, ref])).values());
  const found = await Promise.all(unique.map(async ref => {
    if (EXACT_EVIDENCE.has(ref.kind)) {
      try {
        const entry = await request<EvidenceEntry>("GET", `/evidence/${encodeURIComponent(ref.kind)}/${encodeURIComponent(ref.id)}`, undefined, signal);
        if (entry?.ref?.kind !== ref.kind || entry.ref.id !== ref.id) throw new ApiError({code:"invalid_response",message:"The cited evidence could not be verified."});
        return entry;
      }
      catch (error) {
        if (error instanceof ApiError && error.code === "not_found") return null;
        if (!(error instanceof ApiError && error.code === "route_missing")) throw error;
      }
    }
    return (await legacy()).find(entry => entry.ref.kind === ref.kind && entry.ref.id === ref.id) ?? null;
  }));
  return found.filter((entry): entry is EvidenceEntry => entry !== null);
};

export const getDebriefHistoryPage = (before?: string, signal?: AbortSignal) => request<{items: DebriefSummary[]; next_before?: string | null}>("GET", `/debriefs?${new URLSearchParams({limit:"30", ...(before ? {before} : {})})}`, undefined, signal);
