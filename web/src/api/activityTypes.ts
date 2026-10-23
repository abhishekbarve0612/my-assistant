import type { Action } from "./contracts";
export interface Goal { id: string; workspace_id: string; title: string; personal: boolean; state: "active" | "paused" | "achieved" | "dropped"; revision: string }
export interface DailyPlan { id: string; local_date: string; revision: string; available_minutes: number; action_ids: string[]; items: { slot: "primary" | "review" | "stretch"; action_id: string | null; recall_ids: string[]; minutes: number; optional: boolean }[]; missed: string[] }
export interface Bookmark { workspace_id: string; revision: string; resolved: string[]; difficulty: string | null; next_step: string; refs: { kind: string; id: string; unavailable?: boolean }[]; origin: string }
export interface RecallItem { id: string; workspace_id: string; question: string; answer_hint: string; origin: { kind: string; id: string }; interval_days: number; due_on: string | null; state: "proposed" | "active" | "dismissed" }
export interface Feedback { id: string; text: string; rubric: string | null; origin: string; disputed: boolean; disputes: { id: string; reason: string }[] }
export interface Repair { id: string; workspace_id: string; attempt_id: string; title: string; prompt: string; state: "suggested" | "accepted" | "dismissed" }
export type Evidence = "self_report" | "artifact_submitted" | "rubric_reviewed" | "execution_checked";
export interface Attempt { id: string; workspace_id: string; action_id: string | null; prompt: string; answer: string; hints_used: number; evidence_type: Evidence; feedback: Feedback[]; repair: Repair | null; created_at: string }
export interface AttemptInput { prompt: string; answer: string; hints_used: number; action_id: string | null }
export interface CatchUp { id: string; items: { title: string; target_kind: string; target_id: string; due_at: string; reminder_id?: string }[] }
export interface CheckinProposal { id: string; goal_id: string; change: string; reason: string; state: "suggested" | "accepted" | "declined" }
export interface WeeklyCheckin { id: string; week_start: string; summary: { goals: { goal_id: string; title: string; personal: boolean; state: string; completed: string[]; dropped: string[] }[]; todos: { completed: string[]; dropped: string[] }; focus: string[] }; proposals: CheckinProposal[] }
export interface ActionInput { reason: string; title: string; minutes: number; finish_condition: string; goal_id: string | null; smaller_version: string | null; smaller_minutes: number | null }
export type ActionState = Action["state"];
