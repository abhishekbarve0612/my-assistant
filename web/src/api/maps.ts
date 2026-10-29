import { request } from "./client";

/** Learning maps, Learn mode and today's session (whole-app plan R3-R5). */
export type NodeStatus = "new" | "learning" | "solid" | "skip";
export type EvidenceState = "not_started" | "shaky" | "fading" | "solid" | "practising";
export interface Evidence { state: EvidenceState; words: string; linked: number; practice: number; recent_mistakes: string[]; open_misconceptions: number; recall_chance: number | null; last_practised: string | null }
export interface MapResource { kind: "location" | "link"; source_id?: string; location_id?: string; url?: string; title?: string; label?: string; found?: string }
export interface MapNode { id: string; key: string; title: string; why: string; position: number; needs: string[]; labs: string[]; general: boolean; status: NodeStatus; evidence: Evidence; suggestion: NodeStatus | null; resources: MapResource[] }
export interface MapNodeDetail extends MapNode { map_id: string; workspace_id: string; linked: { kind: string; id: string; label: string; by: "match" | "owner" }[]; learner_summary: string }
export interface NextUp { id: string; title: string; why: string }
export interface LearningMapSummary { id: string; workspace_id: string; title: string; summary: string; origin: "seed" | "built" | "headings"; seed_id: string | null; state: "proposed" | "active" | "dismissed"; counts: Record<NodeStatus, number>; next: NextUp | null }
export interface LearningMap extends LearningMapSummary { nodes: MapNode[] }
export interface StarterMap { id: string; title: string; summary: string; topics: number }
export type LearnStep = "warm_up" | "explain" | "check" | "wrap" | "done";
export interface LearnSession { id: string; workspace_id: string; thread_id: string; node_id: string; step: LearnStep; explains: number; notes: { step: string; note: string }[]; state: "active" | "ended"; created_at: string; ended_at: string | null }

export type SessionPart =
  | { kind: "warm_up"; title: string; minutes: number; items: { recall_id: string; question: string; topic: string | null; chance: number | null }[] }
  | { kind: "learn"; title: string; minutes: number; node_id: string; map_title: string; why: string }
  | { kind: "dsa_revisit"; title: string; minutes: number; problem_id: string; revisit_id: string; text: string }
  | { kind: "interview_question"; title: string; minutes: number; question_id: string; question_kind: string; text: string; chance: number }
  | { kind: "lab"; title: string; minutes: number; lab_id: string }
  | { kind: "task"; title: string; minutes: number; task_key: string }
  | { kind: "close"; title: string; minutes: number };
export interface DailySession { id: string; workspace_id: string; day: string; minutes: number; parts: SessionPart[]; step: number; state: "planned" | "active" | "closed"; note: string; closed_at: string | null }

const enc = encodeURIComponent;
const rid = () => crypto.randomUUID();

export const listStarterMaps = async (signal?: AbortSignal) => (await request<{ items: StarterMap[] }>("GET", "/maps/seeds", undefined, signal)).items;
export const listMaps = async (workspaceId: string, signal?: AbortSignal) => (await request<{ items: LearningMapSummary[] }>("GET", `/maps?${new URLSearchParams({ workspace_id: workspaceId })}`, undefined, signal)).items;
export const getMap = (id: string, signal?: AbortSignal) => request<LearningMap>("GET", `/maps/${enc(id)}`, undefined, signal);
export const adoptStarterMap = (workspaceId: string, seed: string) => request<LearningMap>("POST", "/maps/seed", { workspace_id: workspaceId, seed, request_id: rid() });
export const buildMap = (workspaceId: string, subject: string) => request<{ job_id: string; state: string }>("POST", "/maps/build", { workspace_id: workspaceId, subject, request_id: rid() });
export const acceptMap = (id: string) => request<LearningMap>("POST", `/maps/${enc(id)}/accept`, { request_id: rid() });
export const dismissMap = (id: string) => request<LearningMap>("POST", `/maps/${enc(id)}/dismiss`, { request_id: rid() });
export const getMapNode = (id: string, signal?: AbortSignal) => request<MapNodeDetail>("GET", `/map-nodes/${enc(id)}`, undefined, signal);
export const setNodeStatus = (id: string, status: NodeStatus) => request<LearningMap>("POST", `/map-nodes/${enc(id)}/status`, { status, request_id: rid() });
export const startLearn = (nodeId: string, requestId: string = rid(), threadId?: string) => request<LearnSession>("POST", `/map-nodes/${enc(nodeId)}/learn`, { request_id: requestId, ...(threadId ? { thread_id: threadId } : {}) });
export const threadLearn = async (threadId: string, signal?: AbortSignal) => (await request<{ session: LearnSession | null }>("GET", `/threads/${enc(threadId)}/learn`, undefined, signal)).session;
export const endLearn = async (threadId: string) => (await request<{ session: LearnSession | null }>("POST", `/threads/${enc(threadId)}/learn/end`)).session;

export const todaySession = (workspaceId?: string, minutes?: number, signal?: AbortSignal) => {
  const query = new URLSearchParams({ ...(workspaceId ? { workspace_id: workspaceId } : {}), ...(minutes ? { minutes: String(minutes) } : {}) });
  return request<DailySession>("GET", `/today/session${query.size ? `?${query}` : ""}`, undefined, signal);
};
export const startSession = (id: string) => request<DailySession>("POST", `/today/session/${enc(id)}/start`);
export const stepSession = (id: string, done: number) => request<DailySession>("POST", `/today/session/${enc(id)}/step`, { done });
export const closeSession = (id: string, note: string) => request<DailySession>("POST", `/today/session/${enc(id)}/close`, { note });
