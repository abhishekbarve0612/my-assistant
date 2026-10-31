import { request } from "./client";
import type { Activity } from "./learningActivities";

export interface MissionCatalogItem { catalog_id: string; version: number; title: string; summary: string; topic_tags: string[]; checkpoint_count: number; flawed_answer_exercise: boolean; fictional: true }
export type MissionCheckpoint = { id: string; title: string; situation: string } & ({ kind: "choice"; choices: { id: string; text: string }[] } | { kind: "activity"; activity: Activity });
export interface Mission { id: string; workspace_id: string; thread_id: string | null; catalog_id: string; catalog_version: number; title: string; summary?: string; fictional: true; flawed_answer_exercise?: boolean; unavailable: boolean; state: "active" | "paused" | "completed" | "ended"; revision: number; checkpoint_count: number; checkpoint_index: number; checkpoint: MissionCheckpoint | null; history: { checkpoint_id: string; consequence: string; choice_text?: string; activity_run_id?: string; attempt_id?: string }[]; debrief?: { text: string; limitations: string; supported_gap: string | null; selected_next_step: string | null; attempt_ids: string[] } }
export type MissionAction = { type: "choose"; choice_id: string } | { type: "submit_activity"; checkpoint_id: string; activity_run_id: string } | { type: "pause" | "resume" | "end" };
export const missionCatalog = (signal?: AbortSignal) => request<{ items: MissionCatalogItem[] }>("GET", "/learning/missions/catalog", undefined, signal);
export const getMission = (id: string, signal?: AbortSignal) => request<Mission>("GET", `/learning/missions/${encodeURIComponent(id)}`, undefined, signal);
export const startMission = (body: { workspace_id: string; thread_id: string; catalog_id: string; request_id: string }) => request<Mission>("POST", "/learning/missions", body);
export const actOnMission = (id: string, body: { action: MissionAction; expected_revision: number; request_id: string }) => request<Mission>("POST", `/learning/missions/${encodeURIComponent(id)}/actions`, body);
