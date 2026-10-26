import { newRequestId, request } from "./client";
import type { InterviewKind } from "./contracts";

export type GapLevel = "none" | "some" | "strong";
export interface JobSkill {
  key: string; label: string; kind: InterviewKind | "other"; must: boolean; quote: string;
  evidence: { level: GapLevel; reading: number; answers: number; recall: number; interview: { sessions: number; median: number } | null; why: string };
}
export interface PlanItem {
  week: number; kind: "learn" | "practice" | "dsa" | "mock"; title: string; minutes: number;
  skill: string | null; how: string; finish: string; interview_kind?: InterviewKind;
}
export interface JobPrepSummary {
  id: string; workspace_id: string; title: string; company: string | null; weeks: number;
  state: "analysing" | "ready" | "failed"; found_by: "model" | "list" | null; role: string | null;
  goal_id: string | null; problem: string | null; created_at: string; gaps: Record<GapLevel, number>;
}
export interface JobPrep extends JobPrepSummary { description: string; skills: JobSkill[]; plan: PlanItem[]; later: string[] }

export const listJobPreps = (signal?: AbortSignal) => request<{ items: JobPrepSummary[] }>("GET", "/job-preps", undefined, signal).then((r) => r.items);
export const getJobPrep = (id: string, signal?: AbortSignal) => request<JobPrep>("GET", `/job-preps/${encodeURIComponent(id)}`, undefined, signal);
export const createJobPrep = (body: { workspace_id: string; title: string; company: string | null; description: string; weeks: number }, requestId = newRequestId()) =>
  request<JobPrep>("POST", "/job-preps", { ...body, request_id: requestId });
/** Adds the plan to goals: one goal, an action per item due at the end of its week. */
export const adoptJobPrep = (id: string, requestId = newRequestId()) => request<JobPrep>("POST", `/job-preps/${encodeURIComponent(id)}/adopt`, { request_id: requestId });
export const deleteJobPrep = (id: string) => request<void>("DELETE", `/job-preps/${encodeURIComponent(id)}`);
