import type { Thread } from './contracts';
export interface PersonalSpace { workspace_id: string; thread: Thread }
export interface PersonalGoal { id: string; title: string; state: string; revision: string; personal: boolean }
export interface Practice { id: string; goal_id: string; title: string; minutes: number; smaller_version: string; smaller_minutes: number; state: string }
export interface Suggestion { id: string; goal_id: string; text: string; minutes: number; smaller_version: string; kind: string; state: string; action_id: string | null }
export interface Reflection { id: string; summary: string; next_step: string | null; care_response: string | null; created_at: string }
export interface RoutineItem { id: string; kind: string; title: string; enabled: boolean; schedule: Record<string, unknown> }
export interface ReminderPreferences { quiet_start: string; quiet_end: string; max_action_reminders: number; browser_notifications: boolean; morning_prompt: string | null; weekly_checkin_day: number | null; weekly_checkin_time: string; commission_time: string }
export interface MemoryRecord { id: string; text: string; revision: string; kind: string; personal: boolean; workspace_id: string | null }
export interface MemorySettings { memory_enabled: boolean; personal_in_learning: boolean }
export interface ExportJob { id: string; state: string; result?: Record<string, unknown> | null; error?: unknown }
