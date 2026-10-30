import { request } from "./client";

/** Learning maps, Learn mode and today's session (whole-app plan R3-R5). */
export type NodeStatus = "new" | "learning" | "solid" | "skip";
export type EvidenceState = "not_started" | "shaky" | "fading" | "solid" | "practising";
export interface Evidence { state: EvidenceState; words: string; linked: number; practice: number; recent_mistakes: string[]; open_misconceptions: number; recall_chance: number | null; last_practised: string | null }
export interface MapResource { kind: "location" | "link"; source_id?: string; location_id?: string; url?: string; title?: string; label?: string; found?: string }
export interface RelatedTopic { id: string; title: string; by: "model" | "match" }
export interface MapNode { id: string; key: string; title: string; why: string; position: number; parent_id: string | null; depth: number; children: string[]; progress?: { done: number; total: number }; needs: string[]; related: RelatedTopic[]; labs: string[]; general: boolean; status: NodeStatus; evidence: Evidence; suggestion: NodeStatus | null; resources: MapResource[] }
export interface Breakdown { id: string; node_id: string; map_id: string; state: "building" | "proposed" | "accepted" | "dismissed" | "failed"; instruction: string; children: { key: string; title: string; why: string; from_sources: boolean }[]; problem: string; job_id: string | null; created_at: string }
export interface TopicNoteLink { id: string; title: string; kind: string; href: string }
export interface MapNodeDetail extends MapNode { map_id: string; workspace_id: string; linked: { kind: string; id: string; label: string; by: "match" | "owner" }[]; learner_summary: string; path: { id: string; title: string }[]; notes: TopicNoteLink[]; notes_jobs: { job_id: string; state: string }[]; breakdown: Breakdown | null }
export type MadeFrom = "sources" | "goal" | "question";
export interface FoundPage { title: string; url: string; snippet: string; saved: boolean }
export interface TopicEstimate { sources: number; needs_pages: boolean; upper_bound_usd?: number | null; live?: boolean; calls?: number; minutes_to_read?: number; shape?: string }
export type GraphKind = "topic" | "note" | "source" | "missing";
export type EdgeKind = "parent" | "needs" | "related" | "about" | "mentions" | "link" | "builds_on" | "cites";
export interface GraphDot { id: string; kind: GraphKind; label: string; links: number; node_id?: string; map_id?: string; map_title?: string; status?: NodeStatus; depth?: number; note_id?: string; href?: string; note_kind?: string; source_id?: string }
export interface GraphEdge { source: string; target: string; kind: EdgeKind; label?: string }
export interface LinkGraph { workspace_id: string; focus: string | null; nodes: GraphDot[]; edges: GraphEdge[]; counts: { topics: number; notes: number; sources: number; missing: number; unlinked: number } }
export interface NoteLinks { note_id: string; links: { text: string; target: GraphDot }[]; topics: (GraphDot & { why: "about" | "mentions" })[]; graph: LinkGraph }
export interface NextUp { id: string; title: string; why: string }
export interface LearningMapSummary { id: string; workspace_id: string; title: string; summary: string; origin: "seed" | "built" | "headings"; seed_id: string | null; made_from: MadeFrom; instruction: string; state: "proposed" | "active" | "dismissed"; counts: Record<NodeStatus, number>; topics: number; levels: number; progress: { done: number; total: number }; next: NextUp | null }
export interface LearningMap extends LearningMapSummary { nodes: MapNode[] }
export interface StarterMap { id: string; title: string; summary: string; topics: number }
export type LearnStep = "warm_up" | "explain" | "check" | "wrap" | "done";
export interface LearnSession { id: string; workspace_id: string; thread_id: string; node_id: string; step: LearnStep; explains: number; notes: { step: string; note: string }[]; state: "active" | "ended"; created_at: string; ended_at: string | null; revision?: number; checkpoint_id?: string | null }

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
export const buildMap = (workspaceId: string, subject: string, madeFrom: MadeFrom = "sources", instruction = "") => request<{ job_id: string; state: string }>("POST", "/maps/build", { workspace_id: workspaceId, subject, made_from: madeFrom, instruction, request_id: rid() });
export const acceptMap = (id: string) => request<LearningMap>("POST", `/maps/${enc(id)}/accept`, { request_id: rid() });
export const dismissMap = (id: string) => request<LearningMap>("POST", `/maps/${enc(id)}/dismiss`, { request_id: rid() });
export const getMapNode = (id: string, signal?: AbortSignal) => request<MapNodeDetail>("GET", `/map-nodes/${enc(id)}`, undefined, signal);
export const setNodeStatus = (id: string, status: NodeStatus) => request<LearningMap>("POST", `/map-nodes/${enc(id)}/status`, { status, request_id: rid() });
export const breakDown = (nodeId: string, instruction = "") => request<Breakdown>("POST", `/map-nodes/${enc(nodeId)}/breakdown`, { instruction, request_id: rid() });
export const getBreakdown = (id: string, signal?: AbortSignal) => request<Breakdown>("GET", `/map-breakdowns/${enc(id)}`, undefined, signal);
export const acceptBreakdown = (id: string) => request<Breakdown>("POST", `/map-breakdowns/${enc(id)}/accept`, { request_id: rid() });
export const dismissBreakdown = (id: string) => request<Breakdown>("POST", `/map-breakdowns/${enc(id)}/dismiss`, { request_id: rid() });
export const findTopicPages = (nodeId: string) => request<{ query: string; engine: string; pages: FoundPage[] }>("POST", `/map-nodes/${enc(nodeId)}/pages/find`, { request_id: rid() });
export const saveTopicPages = (nodeId: string, urls: string[]) => request<{ saved: { source_id: string; name: string; url: string }[]; failed: { url: string; message: string }[]; topic: MapNodeDetail }>("POST", `/map-nodes/${enc(nodeId)}/pages`, { urls, request_id: rid() });
export const topicNoteEstimate = (nodeId: string, signal?: AbortSignal) => request<TopicEstimate>("GET", `/map-nodes/${enc(nodeId)}/notes/estimate`, undefined, signal);
export const makeTopicNote = (nodeId: string, length: "short" | "standard" | "deep" = "standard") => request<{ job: { id: string; state: string } }>("POST", `/map-nodes/${enc(nodeId)}/notes`, { length, request_id: rid() });
export const workspaceGraph = (workspaceId: string, focus?: string, signal?: AbortSignal) => request<LinkGraph>("GET", `/workspaces/${enc(workspaceId)}/graph${focus ? `?${new URLSearchParams({ focus })}` : ""}`, undefined, signal);
export const noteLinks = (noteId: string, signal?: AbortSignal) => request<NoteLinks>("GET", `/notes/${enc(noteId)}/links`, undefined, signal);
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
