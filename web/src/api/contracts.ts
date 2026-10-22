/**
 * Types shared with the backend (spec §6). Usage and cost types are adapted from Chatty's api.ts.
 *
 * Routes already on main: health, auth, workspaces, threads, settings, budgets, usage, jobs.
 * The rest follow the spec and the owning workstream's stated shapes; until those routes merge,
 * the fake server in api/fake.ts implements them.
 */

export type CostStatus = "exact" | "partial" | "unpriced" | "demo" | "unknown";

/** What one model call cost. usd is a lower bound when status is "partial". */
export interface Cost {
  call_id?: number;
  status: CostStatus;
  usd: number | null;
  model: string | null;
  input_tokens: number;
  cache_write_tokens: number;
  cache_read_tokens: number;
  output_tokens: number | null;
  parts_usd: Partial<Record<"input" | "cache_write" | "cache_read" | "output", number>>;
  uncached_usd?: number | null;
}

export interface SpendTotal {
  key?: string | null;
  label?: string;
  calls: number;
  usd: number;
  uncached_usd: number;
  /** Calls whose cost is a lower bound or unknown. */
  incomplete: number;
  input_tokens: number;
  cache_write_tokens: number;
  cache_read_tokens: number;
  output_tokens: number;
  completed?: number;
  stopped?: number;
  failed?: number;
  saved_usd?: number;
  avg_duration_ms?: number | null;
  first_at?: string | null;
  last_at?: string | null;
}

export interface Health {
  ok: boolean;
  provider_mode: "demo" | "live";
}

/** Loopback use never needs a passphrase; any other bind shows the login page. */
export interface AuthSession {
  mode: "loopback" | "login";
  authenticated: boolean;
}

export interface Workspace {
  id: string;
  title: string;
  created_at: string;
}

export type ThreadRole = "tutor" | "coach" | "mentor";

export interface Thread {
  id: string;
  workspace_id: string;
  title: string;
  role: ThreadRole;
  created_at: string;
}

export type Directness = "gentle" | "direct" | "blunt";
export type Initiative = "on_request" | "within_goals";
export type Detail = "brief" | "balanced" | "deep";
export type Language = "english" | "hinglish";

export interface DeliverySettings {
  directness: Directness;
  initiative: Initiative;
  detail: Detail;
  language: Language;
  timezone: string;
}

/** Limits cross the API as decimal USD strings; null means no paid budget is configured. */
export interface Budgets {
  session_limit_usd: string | null;
  day_limit_usd: string | null;
}

export interface UsageDay {
  day: string;
  day_limit_usd: string;
  committed_usd: string;
  observed_usd: string;
  held_usd: string;
  in_flight_usd: string;
  missing_usage_count: number;
  discrepancies: { overage_usd: string; [key: string]: unknown }[];
  price_as_of: string;
  price_source: string;
}

export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "needs_reconciliation";

export interface Job {
  id: string;
  workspace_id: string;
  kind: string;
  state: JobState;
  attempts: number;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

// Conversation (workstream A, Task 6). Turn events are `{turn_id, seq, type, payload}`.

export interface Message {
  id: string;
  role: "user" | "assistant";
  text: string;
  created_at: string;
  turn_id: string | null;
  /** partial: the reply was stopped or failed after some text arrived. */
  state: "complete" | "partial";
  /** The role an assistant reply was written in; null on the owner's messages. */
  answered_as?: ThreadRole | null;
}

export interface ThreadMessages {
  items: Message[];
  /** A turn still running when the page loaded; the client replays its events from the start. */
  running_turn: { turn_id: string; last_seq: number } | null;
}

export interface TurnCreated {
  turn_id: string;
  thread_id: string;
  user_message: Message;
  state: "running";
}

export type TurnEventType = "accepted" | "text_delta" | "tool_activity" | "completed" | "stopped" | "error";

export interface TurnEvent {
  turn_id: string;
  seq: number;
  type: TurnEventType;
  payload: Record<string, unknown>;
}

export const TERMINAL_EVENTS: ReadonlySet<string> = new Set(["completed", "stopped", "error"]);

/** A turn's charge, from its terminal event. microusd is null when unknown. */
export interface TurnCost {
  status: CostStatus;
  microusd: number | null;
}

export interface ToolActivity {
  call_id: string;
  name: string;
  summary: string;
  state: "running" | "done" | "failed";
}

// About me (workstream D, Task 11). Onboarding fills it; inferred facts arrive as proposals.

export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
export type RoutineAnchor = "wake" | "morning" | "lunch" | "evening" | "night" | "sleep";

export interface Profile {
  work_hours: Partial<Record<Weekday, { start: string; end: string } | null>>;
  work_location: Partial<Record<Weekday, string>>;
  routine: Partial<Record<RoutineAnchor, string>>;
  weekly_availability: Partial<Record<Weekday, number>>;
  goals: string[];
  directness: Directness;
  language: Language;
  motivators: string[];
  avoid_topics: string[];
  /** "initial" until the profile is first saved. */
  revision: string;
  /** Null until the owner finishes or skips the first-run conversation. */
  onboarded_at: string | null;
}

export type ProfileField = Exclude<keyof Profile, "revision" | "onboarded_at">;

export interface ProfileProposal {
  id: string;
  field: ProfileField;
  value: unknown;
  reason: string;
  origin_message_id: string | null;
  created_at: string;
}

export interface ProfileResponse {
  profile: Profile;
  proposals: ProfileProposal[];
}

// Actions (workstream C, Task 10).

export type ActionKind = "suggestion" | "commitment" | "open_question" | "todo";
export type ActionState = "suggested" | "accepted" | "in_progress" | "completed" | "deferred" | "dropped";

export interface Action {
  id: string;
  workspace_id: string;
  kind: ActionKind;
  goal_id: string | null;
  title: string;
  reason: string;
  minutes: number;
  finish_condition: string;
  smaller_version: string | null;
  smaller_minutes: number | null;
  state: ActionState;
  deferred_until: string | null;
  due_at: string | null;
  personal: boolean;
  refs: { kind: string; id: string; unavailable?: boolean }[];
  origin_message_id: string | null;
  created_by: "assistant" | "owner";
  planned_on: string | null;
  revision: string;
  created_at: string;
  updated_at: string;
}

/**
 * One assistant-filed item awaiting the owner. The inbox is a client-side view over the owning
 * modules' records: About me proposals and suggested actions.
 */
export type InboxItem =
  | { kind: "profile_proposal"; id: string; proposal: ProfileProposal }
  | { kind: "action"; id: string; action: Action; workspaceTitle: string | null };

// Source folders (workstream B, Task 8) and calendar (workstream C, Task 16), used by Settings.

export interface SourceFolder {
  id: string;
  path: string;
  kind: "web_notes" | "plain";
  scan_interval_s: number;
  /** Null means every workspace can search it. */
  workspace_ids: string[] | null;
  last_scan_at: string | null;
  status: "ok" | "scanning" | "unavailable";
  last_report: { added: number; changed: number; removed: number; skipped: { path: string; reason: string }[] } | null;
}

export interface CalendarStatus {
  connected: boolean;
  calendar_name: string | null;
}
