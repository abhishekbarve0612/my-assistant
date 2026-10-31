import { request } from "./client";
import type { LearnSession } from "./maps";
import type { TeachingBoardData } from "./teachingBoards";
import type { Mission } from "./learningMissions";

export type ActivityKind = "choose" | "order" | "predict" | "spot_mistake" | "explain" | "compare" | "complete_diagram" | "teach_back";
export type Answer = string | string[] | Record<string, string> | number | boolean;
export interface Activity {
  id: string; workspace_id: string; topic_id?: string | null; thread_id?: string | null;
  kind: ActivityKind; prompt: string; state: string; revision: number;
  choices?: { id: string; text: string }[]; items?: { id: string; text: string }[];
  nodes?: { id: string; text: string }[]; edges?: { from: string; to: string }[]; unit?: string; prediction_type?: "number" | "boolean";
  hints: string[]; hints_remaining: number; revealed_answer?: Answer;
  attempt_id: string | null; feedback: { id: string; text: string; rubric: string; outcome: string; origin: string } | null;
  review_status?: "pending" | "self_review"; review_message?: string; problem?: string;
  session_id?: string | null; checkpoint_id?: string | null;
}
export interface CatalogItem { id: string; kind: ActivityKind; prompt: string; review: string }
export interface StuckEpisode {
  id: string; revision: number; state: string; message: string; reason: string; reason_confirmed: number;
  prompt: string; interventions: string[]; intervention: string | null; needs_alternative: boolean; return_step: string | null;
}
export interface LearningState { activity: Activity | null; stuck: StuckEpisode | null; learn: LearnSession | null; board?: TeachingBoardData | null; mission?: Mission | null }
export interface Assistance { level: string; reason: string; optional: boolean; reviewed_variant: CatalogItem | null }
export interface Overlay { id: string; revision: number; state: string; kind: string; text: string; anchor_key: string; supporting_refs: { kind: string; id: string }[] }
export interface OverlayList { note_id: string; revision_id: string; items: Overlay[]; manifest: { complete: boolean; segments: { anchors: { key: string; label: string; kind: string }[] }[] } }
export interface Skim { note_id: string; revision_id: string; complete: boolean; summary: string; headings: string[]; trap: string | null; diagram: { title: string; text: string; variant: string; nodes: { id: string; label: string; sub: string }[]; edges: { from: string; to: string; label: string }[] } | null; question: { key: string; text: string } | null }
export interface ActivityCommand { action: { type: "hint" | "reveal" | "submit" | "pause" | "resume"; value?: Answer }; expected_revision: number; request_id: string }
const id = encodeURIComponent;
export const companionCapabilities = (signal?: AbortSignal) => request<{ learning: boolean; visual: boolean; personal: boolean }>("GET", "/learning/companion-capabilities", undefined, signal);
export const activityCatalog = (signal?: AbortSignal) => request<{ items: CatalogItem[] }>("GET", "/learning/activity-catalog", undefined, signal);
export const learningState = (thread: string, signal?: AbortSignal) => request<LearningState>("GET", `/threads/${id(thread)}/learning-state`, undefined, signal);
export const getActivity = (run: string, signal?: AbortSignal) => request<Activity>("GET", `/learning/activities/${id(run)}`, undefined, signal);
export const actOnActivity = (run: string, command: ActivityCommand) => request<Activity>("POST", `/learning/activities/${id(run)}/actions`, command);
export const newActivity = (body: { workspace_id: string; thread_id: string; topic_id?: string; kind: ActivityKind; fixture_id?: string; request_id: string }) => request<Activity>("POST", "/learning/activities", body);
export const startStuck = (body: { thread_id: string; message: string; reason?: string; request_id: string }) => request<StuckEpisode>("POST", "/learning/stuck", body);
export const changeStuck = (episode: StuckEpisode, path: "intervention" | "outcome", value: string, request_id: string) => request<StuckEpisode>("POST", `/learning/stuck/${id(episode.id)}/${path}`, { [path]: value, expected_revision: episode.revision, request_id });
export const getAssistance = (topic: string, signal?: AbortSignal) => request<Assistance>("GET", `/map-nodes/${id(topic)}/assistance`, undefined, signal);
export const getOverlays = (note: string, revision: string, signal?: AbortSignal) => request<OverlayList>("GET", `/notes/${id(note)}/learning-overlays?revision_id=${id(revision)}`, undefined, signal);
export const getSkim = (note: string, revision: string, signal?: AbortSignal) => request<Skim>("GET", `/notes/${id(note)}/skim?revision_id=${id(revision)}`, undefined, signal);
export const decideOverlay = (overlay: Overlay, decision: "accept" | "dismiss", request_id: string) => request<Overlay>("POST", `/note-learning-overlays/${id(overlay.id)}/${decision}`, { expected_revision: overlay.revision, request_id });
export const revealSkim = (note: string, revision: string, request_id: string) => request<{ key: string; answer: Answer }>("POST", `/notes/${id(note)}/skim/reveal`, { revision_id: revision, request_id });
