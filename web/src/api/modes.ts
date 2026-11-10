import { newRequestId, request } from "./client";

/** Study modes and study rules (focused-assistant plan, study modes step). */
export interface StudyMode { name: string; label: string; hint: string }
export interface StudyRule { id: string; text: string }
export interface ThreadRules { override: boolean; rules: StudyRule[]; workspace_rules: StudyRule[] }
export interface ModeHint { mode?: string; rule?: string }

const enc = encodeURIComponent;
const withId = <B extends object>(body: B) => ({ ...body, request_id: newRequestId() });

export const listModes = () => request<{ default: string; items: StudyMode[] }>("GET", "/modes");
export const setThreadMode = (threadId: string, mode: string) =>
  request<{ id: string; mode: string }>("PUT", `/threads/${enc(threadId)}/mode`, withId({ mode }));
export const getThreadRules = (threadId: string) => request<ThreadRules>("GET", `/threads/${enc(threadId)}/rules`);
export const putThreadRules = (threadId: string, rules: string[]) =>
  request<ThreadRules>("PUT", `/threads/${enc(threadId)}/rules`, withId({ rules }));
export const resetThreadRules = (threadId: string) =>
  request<ThreadRules>("POST", `/threads/${enc(threadId)}/rules/reset`, withId({}));
export const putWorkspaceRules = (workspaceId: string, rules: string[]) =>
  request<{ rules: StudyRule[] }>("PUT", `/workspaces/${enc(workspaceId)}/rules`, withId({ rules }));

export interface DrillState {
  id: string;
  state: "active" | "done" | "ended";
  subject: string;
  position: number;
  total: number;
  tally: { correct: number; partly: number; wrong: number; skipped: number };
}
export const getDrill = (threadId: string) => request<{ drill: DrillState | null }>("GET", `/threads/${enc(threadId)}/drill`);
export const endDrill = (threadId: string) => request<{ drill: DrillState | null }>("POST", `/threads/${enc(threadId)}/drill/end`, withId({}));
