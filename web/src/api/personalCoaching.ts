import { ApiError, request } from "./client";
import type { MemoryRecord } from "./mentorTypes";

export type SupportMode = "listen" | "perspective" | "plan";
export interface HabitInput { goal_id: string; title: string; cue: string; action: string; obstacle: string; smaller_action: string; review_on: string | null; support_mode: SupportMode; reminder?: { at?: string | null; anchor?: string | null; days: string[] } | null; base_id?: string | null; base_revision?: number | null }
export interface Habit extends HabitInput { id: string; revision: number; state: string; support_state: string; support_message: string; checkins: { id: string; outcome: string; note: string | null; self_report: boolean }[] }
export interface RehearsalInput { situation: string; desired_behavior: string; counterpart_role: string; intensity: "gentle" | "ordinary" | "challenging"; support_mode: SupportMode; continuation_of?: string | null }
export interface Rehearsal extends RehearsalInput { id: string; thread_id: string; workspace_id: string; revision: number; completed_turns: number; state: "active" | "paused" | "debriefing" | "finished" | "ended"; simulation: true; turns?: { user_message_id: string | null }[]; debrief: { status: string; reason: string; quote: string | null; observation: string | null; alternative: string | null; experiment: string | null } | null }
export interface MemoryExplanation extends MemoryRecord { basis: "owner_statement" | "observed_attempts" | "assistant_hypothesis" | "legacy_unknown"; freshness: string; supporting_refs: { kind: string; id: string; status: string }[]; last_confirmed_at?: string | null; review_after?: string | null }
const id = encodeURIComponent;
export const listHabits = (signal?: AbortSignal) => request<{ items: Habit[] }>("GET", "/me/habits", undefined, signal);
export const proposeHabit = (input: HabitInput, request_id: string) => request<Habit>("POST", "/me/habits", { ...input, request_id });
export const decideHabit = (habit: Habit, decision: "accept" | "dismiss", request_id: string) => request<Habit>("POST", `/me/habits/${id(habit.id)}/decision`, { decision, expected_revision: habit.revision, request_id });
export const checkHabit = async (habit: Habit, outcome: string, note: string, request_id: string) => {
  await request<{ id: string; experiment_id: string; outcome: string; self_report: true }>("POST", `/me/habits/${id(habit.id)}/check-ins`, { outcome, note: note || null, expected_revision: habit.revision, request_id });
  return request<Habit>("GET", `/me/habits/${id(habit.id)}`);
};
export const mutationUncertain = (failure: unknown) => !(failure instanceof ApiError) || failure.code === "offline" || failure.status >= 500;
export const transitionHabit = (habit: Habit, state: string, request_id: string) => request<Habit>("POST", `/me/habits/${id(habit.id)}/state`, { state, expected_revision: habit.revision, request_id });
export const listRehearsals = (signal?: AbortSignal) => request<{ items: Rehearsal[] }>("GET", "/me/rehearsals", undefined, signal);
export const startRehearsal = (input: RehearsalInput, request_id: string) => request<Rehearsal>("POST", "/me/rehearsals", { ...input, request_id });
export const getRehearsal = (key: string, signal?: AbortSignal) => request<Rehearsal>("GET", `/me/rehearsals/${id(key)}`, undefined, signal);
export const finishRehearsal = (item: Rehearsal, request_id: string) => request<Rehearsal>("POST", `/me/rehearsals/${id(item.id)}/finish`, { expected_revision: item.revision, request_id });
export const requestRehearsalFeedback = (item: Rehearsal, request_id: string) => request<Rehearsal>("POST", `/me/rehearsals/${id(item.id)}/feedback`, { expected_revision: item.revision, request_id });
export const cancelRehearsalFeedback = (item: Rehearsal, request_id: string) => request<Rehearsal>("POST", `/me/rehearsals/${id(item.id)}/feedback/cancel`, { expected_revision: item.revision, request_id });
export const transitionRehearsal = (item: Rehearsal, state: "active" | "paused" | "ended", request_id: string) => request<Rehearsal>("POST", `/me/rehearsals/${id(item.id)}/state`, { state, expected_revision: item.revision, request_id });
export const explainMemory = (key: string, signal?: AbortSignal) => request<MemoryExplanation>("GET", `/memory/${id(key)}/explanation`, undefined, signal);
