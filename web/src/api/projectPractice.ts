import { request } from "./client";
export interface PracticeProject { id: string; title: string; summary: string; stack: string; build: string; run: string; modules: number; tasks: number }
export interface PracticeModule { id: string; title: string; summary: string; scope: string[]; reads_from: { path: string; why: string }[]; reading: string[]; shows: string[]; left_out: string[] }
export interface ProjectTask { id: string; written_by: "catalogue" | "assistant"; kind: "build" | "refactor" | "extend"; title: string; brief: string; minutes: number; teaches: string[]; steps: { title: string; task: string; files: string[] }[]; project: string; module: string; done_recently?: boolean }
export interface ProjectSession { id: string; workspace_id: string; task_id: string; written_by: "catalogue" | "assistant"; project_id: string; module_id: string; kind: string; title: string; folder: string; state: "active" | "finished" | "ended"; thread_id: string; link_id: string; workshop: { id: string; state: string | null; steps: { ordinal: number; title: string; state: string }[] }; scope: string[]; reading: string[]; stale: boolean; created_at: string; ended_at: string | null }
export interface ProjectDraft { id: string; workspace_id: string; module_id: string; task_id: string; ask: string; state: "preparing" | "ready" | "rejected" | "no_model" | "dropped"; problem: string | null; original_is_answer: boolean; task: ProjectTask | null; created_at: string; updated_at: string }
export interface ProjectStart { workspace_id: string; task_id: string; request_id: string }
export interface ProjectDraftRequest { workspace_id: string; module_id: string; ask: string; request_id: string }
export interface PracticeWish { id: string; text: string; closest_task_id: string | null; state: "open" | "done" | "dropped"; created_at: string }
const enc = encodeURIComponent;
export const listPracticeProjects = (signal?: AbortSignal) => request<{ items: PracticeProject[] }>("GET", "/practice/projects", undefined, signal).then((r) => r.items);
export const getPracticeProject = (id: string, signal?: AbortSignal) => request<Omit<PracticeProject, "modules"> & { modules: PracticeModule[] }>("GET", `/practice/projects/${enc(id)}`, undefined, signal);
export const getPracticeModule = (id: string, signal?: AbortSignal) => request<PracticeModule & { tasks: ProjectTask[] }>("GET", `/practice/modules/${enc(id)}`, undefined, signal);
export const listProjectTasks = (filter: { about?: string; kind?: string; project?: string }, signal?: AbortSignal) => request<{ items: ProjectTask[] }>("GET", `/practice/tasks?${new URLSearchParams({ limit: "100", ...filter })}`, undefined, signal).then((r) => r.items);
export const listProjectSessions = (signal?: AbortSignal) => request<{ items: ProjectSession[]; active: ProjectSession | null }>("GET", "/practice/sessions?limit=100", undefined, signal);
export const getProjectSession = (id: string, signal?: AbortSignal) => request<ProjectSession>("GET", `/practice/sessions/${enc(id)}`, undefined, signal);
export const startProjectTask = (body: ProjectStart, signal?: AbortSignal) => request<ProjectSession>("POST", "/practice/sessions", body, signal, { replay: false });
export const endProjectTask = (id: string, signal?: AbortSignal) => request<ProjectSession>("POST", `/practice/sessions/${enc(id)}/end`, {}, signal, { replay: false });
export const listProjectDrafts = (signal?: AbortSignal) => request<{ items: ProjectDraft[] }>("GET", "/practice/drafts?limit=100", undefined, signal).then((r) => r.items);
export const getProjectDraft = (id: string, signal?: AbortSignal) => request<ProjectDraft>("GET", `/practice/drafts/${enc(id)}`, undefined, signal);
export const writeProjectTask = (body: ProjectDraftRequest, signal?: AbortSignal) => request<ProjectDraft>("POST", "/practice/drafts", body, signal, { replay: false });
export const dropProjectDraft = (id: string, signal?: AbortSignal) => request<ProjectDraft>("POST", `/practice/drafts/${enc(id)}/drop`, {}, signal, { replay: false });
export const getPracticeMap = (projectId: string, moduleId?: string, signal?: AbortSignal) => request<{ text: string }>("GET", `/practice/projects/${enc(projectId)}/map${moduleId ? `?module=${enc(moduleId)}` : ""}`, undefined, signal);
export const getPracticeFile = (projectId: string, path: string, signal?: AbortSignal) => request<{ path: string; text: string }>("GET", `/practice/projects/${enc(projectId)}/file?${new URLSearchParams({ path })}`, undefined, signal);
export interface NewPracticeWish { text: string; closest_task_id?: string | null }
export const listPracticeWishes = (signal?: AbortSignal) => request<{ items: PracticeWish[] }>("GET", "/practice/wishes", undefined, signal).then((r) => r.items);
// Wishes have no receipt contract. Never transport-replay a mutation after an uncertain response.
export const addPracticeWish = (body: NewPracticeWish, signal?: AbortSignal) => request<PracticeWish>("POST", "/practice/wishes", body, signal, { replay: false });
export const setPracticeWishState = (id: string, state: PracticeWish["state"], signal?: AbortSignal) => request<PracticeWish>("PUT", `/practice/wishes/${enc(id)}`, { state }, signal, { replay: false });
