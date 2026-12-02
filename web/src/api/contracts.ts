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

export type ThreadRole = "study" | "tutor" | "dsa_tutor" | "coach" | "mentor" | "interviewer" | "thinking_partner";

export interface Thread {
  id: string;
  workspace_id: string;
  title: string;
  role: ThreadRole;
  /** What a study thread is for right now: "chat", "ask" or "teach". */
  mode?: string;
  created_at: string;
}

export type Directness = "gentle" | "direct" | "blunt";
export type Initiative = "on_request" | "within_goals";
export type Detail = "brief" | "balanced" | "deep";
export type Language = "english" | "hinglish";

export interface DeliverySettings {
  name?: string;
  directness: Directness;
  initiative: Initiative;
  detail: Detail;
  language: Language;
  /** A tone layered on directness (V3); the interviewer stays neutral. */
  voice?: Voice;
  timezone: string;
}

export type Voice = "plain" | "senior_engineer" | "coach" | "socratic" | "dry_humour";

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

export interface TraceKind {
  name: string;
  calls: number;
  prompt_tokens: number;
  output_tokens: number;
  cache_read_share: number;
  mean_prompt_tokens: number;
  mean_tools_bytes: number;
  charged_microusd: number | null;
  median_ms: number;
}

export interface TraceUnit {
  kind: "turn" | "job" | "call";
  id: string;
  role: string;
  policy: string | null;
  started_at: string;
  rounds: number;
  prompt_tokens: number;
  output_tokens: number;
  cache_read_share: number;
  charged_microusd: number | null;
  duration_ms: number;
  estimated: boolean;
}

export type ResearchMode = "auto" | "provider" | "search" | "off";
export type SearchEngineName = "searxng" | "tavily" | "brave";

export interface SearchEngine {
  name: SearchEngineName;
  configured: boolean;
  free: boolean;
  price_microusd: number | null;
  ready: boolean;
}

export interface ResearchSettings {
  mode: ResearchMode;
  /** Tried in this order (cheapest first); the next one answers when one fails. */
  engines: SearchEngine[];
  search_ready: boolean;
  tavily_price_microusd: number | null;
  brave_price_microusd: number | null;
  brave_configured: boolean;
  brave_ready: boolean;
}

export type MailState = "disconnected" | "pending" | "connected" | "needs_reconnect";

export interface MailStatus {
  configured: boolean;
  state: MailState;
  label: string;
  last_scan_at: string | null;
  suggested: number;
  /** Why checks stopped, when Google refused for a reason only the owner can fix. Older servers omit it. */
  problem?: string | null;
  problem_at?: string | null;
}

export interface MailItem {
  id: string;
  kind: "bill" | "renewal" | "interview" | "deadline";
  title: string;
  due_date: string;
  amount: string;
  quote: string;
  link: string;
  received_at: string;
  state: "suggested" | "accepted" | "dismissed";
  action_id: string | null;
}

export interface CaptureDevice {
  id: string;
  name: string;
  created_at: string;
  last_used_at: string | null;
  token?: string;
}

export interface CapturePayload {
  url: string;
  title: string;
  text: string;
  selection: boolean;
}

export interface CaptureSaved {
  source_id: string;
  revision: string;
  changed: boolean;
  name: string;
  url: string;
  characters: number;
}

export interface CaptureStudyTrack {
  id: string;
  title: string;
}

export interface CaptureStudySaved {
  id: string;
  track_id: string;
  title: string;
  url: string;
  selection: boolean;
  characters: number;
}

export interface StudyVaultStatus {
  initialized: boolean;
  unlocked: boolean;
  recovery_confirmed: boolean;
  created_at?: string;
}

export interface StudySubscription {
  id: string;
  name: string;
  provider: string;
  subject: string;
  expires_on: string | null;
  url: string | null;
  notes: string | null;
  created_at: string;
  updated_at?: string;
}

export type StudySubscriptionInput = Pick<StudySubscription, "name" | "provider" | "subject"> &
  Partial<Pick<StudySubscription, "expires_on" | "url" | "notes">>;

export interface StudyTrack {
  id: string;
  title: string;
  goal: string;
  target_date: string | null;
  pace?: "sustainable" | "balanced" | "intensive";
  tone?: "warm" | "direct";
  study_preferences?: string | null;
  workspace_id?: string | null;
  weekly_minutes: number | null;
  subscription_ids: string[];
  status: "active" | "paused" | "replan_needed" | "completed";
  awaiting_start?: boolean;
  scheduled_from?: string;
  revision: number;
  created_at: string;
  updated_at: string;
}

export type StudyTrackInput = Pick<StudyTrack, "title" | "goal"> &
  Partial<Pick<StudyTrack, "target_date" | "weekly_minutes" | "subscription_ids" | "pace" | "tone" | "study_preferences" | "workspace_id">>;
export type StudyTrackChanges = Partial<StudyTrackInput & Pick<StudyTrack, "status">>;

export interface StudySource {
  id: string;
  track_id: string;
  title: string;
  url: string;
  selection: boolean;
  characters: number;
  captured_at: string;
  state: "captured";
}

export interface StudyPracticeList {
  id: string;
  title: string;
  track_id: string | null;
  discussion_id: string | null;
  url: string | null;
  problem_count: number;
  problems: { id: string; title: string; url: string | null; difficulty: string | null; topics: string }[];
}

export interface StudyMilestone {
  id: string;
  track_id: string;
  title: string;
  finish_condition: string;
  smaller_version: string | null;
  minutes: number;
  target_date: string | null;
  source_id: string | null;
  quote: string | null;
  problems?: { title: string; url: string | null; difficulty: string | null; minutes?: number }[];
  state: "proposed" | "accepted" | "reported_complete" | "dismissed" | "stale" | "needs_review";
  created_at: string;
  updated_at: string;
}

export interface StudyCheckin {
  id: string;
  local_date: string;
  track_id: string;
  milestone_id: string | null;
  state: "completed" | "partial" | "too_much" | "blocked" | "not_today";
  note: string | null;
  created_at: string;
}

export interface StudyAssignment {
  id: string;
  title: string;
  what: string;
  finish_condition: string;
  minutes: number;
  problems: { title: string; url: string | null; difficulty: string | null }[];
}

export interface StudyRecoveryPreferences {
  enabled: boolean;
  allowed: string[];
  excluded: string[];
}

export interface StudySettings {
  enabled: boolean;
  morning_time: string;
  evening_time: string;
  channels: { telegram: boolean; email: boolean };
  availability: Record<Weekday, number>;
  recovery: StudyRecoveryPreferences;
  email_address: string | null;
}

export type StudyDiscussionAction =
  | { kind: "send_note" }
  | { kind: "add_subscription"; id?: string; draft?: Partial<StudySubscriptionInput>; saved?: boolean };

export interface StudyDiscussionMessage {
  role: "user" | "assistant";
  text: string;
  wording?: "model" | "template";
  created_at: string;
  track_id?: string | null;
  actions?: StudyDiscussionAction[];
  direction_draft?: {
    id: string;
    title: string;
    goal: string;
    track_id?: string | null;
    revision?: number | null;
    pace: NonNullable<StudyTrack["pace"]>;
    target_date: string | null;
    weekly_minutes: number | null;
    study_preferences?: string | null;
  };
}

export interface StudyDelivery {
  id: string;
  local_date: string;
  channel: "telegram" | "email";
  kind: "morning" | "evening" | "reset" | "weekly" | "on_demand";
  track_id: string | null;
  state: "dispatching" | "sent" | "failed" | "unknown";
  attempt: number;
  subject: string;
  body: string;
  recipient: string | null;
  provider_ref: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
  authorship?: StudyAuthorship | null;
}

export interface StudyAuthorship {
  trace_id: string;
  models: Record<string, string>;
  sent_despite?: string[];
}

export interface StudyHeldNote {
  requestId: string;
  subject: string;
  body: string;
  failed: string[];
}

export interface StudyCoachData {
  version: number;
  discussion_id?: string | null;
  subscriptions: StudySubscription[];
  tracks: StudyTrack[];
  sources: StudySource[];
  practice_lists?: StudyPracticeList[];
  milestones: StudyMilestone[];
  checkins: StudyCheckin[];
  discussion: StudyDiscussionMessage[];
  deliveries: StudyDelivery[];
  settings: StudySettings;
}

export interface StudyToday {
  local_date: string;
  track: Pick<StudyTrack, "id" | "title" | "goal" | "target_date"> | null;
  milestone: (Pick<
    StudyMilestone,
    "title" | "finish_condition" | "smaller_version" | "minutes" | "target_date" | "source_id" | "state" | "problems"
  > & { id: string | null; suggested_minutes: number; suggested_smaller_version: string | null; source_url?: string | null }) | null;
  available_minutes: number;
  reason?: string;
  why_now?: string;
  checkin: StudyCheckin | null;
  assignment?: StudyAssignment | null;
}

export interface StudyEmailStatus {
  configured: boolean;
  state: "disconnected" | "pending" | "connected" | "needs_reconnect";
  address: string | null;
}

export interface UsageTraces {
  days: number;
  models: Record<string, string>;
  estimated: boolean;
  overall: TraceKind | null;
  turns: { count: number; mean_rounds: number; mean_prompt_tokens: number; median_ms: number; mean_charged_microusd: number | null } | null;
  by_kind: TraceKind[];
  recent: TraceUnit[];
}

export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "needs_reconciliation";

export interface Job {
  id: string;
  workspace_id: string;
  kind: string;
  state: JobState;
  attempts: number;
  result: Record<string, unknown> | null;
  error: { code?: string; message?: string } | null;
  created_at: string;
  updated_at: string;
}

// Conversation (workstream A, Task 6). Turn events are `{turn_id, seq, type, payload}`.

export interface Message {
  id: string;
  ordinal?: number;
  role: "user" | "assistant";
  text: string;
  created_at: string;
  turn_id: string | null;
  /** partial: the reply was stopped or failed after some text arrived. */
  state: "complete" | "partial";
  /** The role an assistant reply was written in; null on the owner's messages. */
  answered_as?: ThreadRole | null;
  /** Confirmed tool changes stored with the reply, distinct from transient activity. */
  actions?: string[];
  limited_by?: string | null;
  turn_state?: "running" | "completed" | "failed" | "stopped";
  error?: { code: string; message: string; retryable: boolean } | null;
  recovery?: { turn_id: string; mode: "retry" | "continue" } | null;
  /** The material a reply cited by number ([1], [2]...), in first-use order. */
  sources?: CitedSource[];
}

export type CitedSource = MaterialRef & { n: number };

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
  /** A mode or rule the message hints at, shown as a one-tap chip. Nothing switches itself. */
  suggest?: { mode?: string; rule?: string };
}

// Turn events and their cost come from the stream reader, which workstream A owns.
export type { TurnCost, TurnEvent } from "./stream";
export { TERMINAL_EVENTS } from "./stream";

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

// Library (workstream B, Task 7). Library operations check the tree revision; note edits also
// check the note revision. Hrefs are stable: moving or renaming a note never changes its URL.

export type NodeKind = "folder" | "study_guide" | "my_note";
export type NoteKind = Exclude<NodeKind, "folder">;

export interface LibraryNode {
  id: string;
  kind: NodeKind;
  title: string;
  href: string;
  position: number;
  updated_at: string;
  children?: LibraryNode[];
}

export interface TrashedNode {
  id: string;
  kind: NodeKind;
  title: string;
  trashed_at: string;
  /** How many notes trashing it took with it. */
  notes: number;
}

export interface LibraryTree {
  revision: string;
  nodes: LibraryNode[];
  trash: TrashedNode[];
}

type Body = { html: string; markdown?: never } | { markdown: string; html?: never };

export type LibraryOperation =
  | { type: "create_folder"; parent_id?: string | null; title: string }
  | ({ type: "create_note"; parent_id?: string | null; kind: NoteKind; title: string; against?: MaterialRef[] } & Body)
  | ({ type: "edit_note"; note_id: string; expected_note_revision: string; title?: string; review_id?: string } & Body)
  | { type: "rename"; node_id: string; title: string }
  | { type: "move"; node_id: string; parent_id?: string | null; position?: number }
  | { type: "reorder"; node_id: string; position: number }
  | { type: "trash"; node_id: string }
  | { type: "restore"; node_id: string };

export interface LibraryResult {
  id: string;
  library_revision: string;
  note_revision: string | null;
  href: string;
  notice: string;
}

export interface NoteRevisionInfo {
  id: string;
  number: number;
  title: string;
  author: "owner" | "assistant";
  created_at: string;
}

export interface Note {
  representation?: "notebook" | "legacy";
  /** Optional review references supplied by newer library responses. */
  against?: MaterialRef[];
  id: string;
  workspace_id: string;
  parent_id: string | null;
  kind: NoteKind;
  title: string;
  href: string;
  trashed: boolean;
  /** The revision `content` belongs to. */
  revision: string;
  revision_number: number;
  current_revision: string;
  format: "html" | "markdown";
  author: "owner" | "assistant";
  content: string;
  created_at: string;
  updated_at: string;
  revisions: NoteRevisionInfo[];
}

// Sources (workstream B, Tasks 8-9).

export interface Source {
  id: string;
  kind: "html" | "markdown" | "text" | "pdf";
  name: string;
  /** Set when the source is a file in a source folder; uploads have null. */
  folder_id: string | null;
  origin: Record<string, unknown>;
  revision: string;
  updated_at: string;
}

export interface IngestionResult {
  source_id: string;
  revision: string;
  changed: boolean;
  chunks: number;
}

/** One stored place in one source (or note) revision, as a citation resolves it. */
export interface SourceLocation {
  kind: "source" | "note";
  source_id: string;
  revision: string;
  location_id: string;
  heading: string;
  text: string;
  page: number | null;
  /** The source's name or the note's title. */
  title: string;
  /** False when a newer revision exists. */
  current: boolean;
  href: string;
}

/**
 * A stored reference: at least a kind and an id. Kinds include source_location (id is the
 * source, plus revision and location_id), source, study_guide, my_note, and action. Anything
 * not "available" is shown as unavailable or unverified, never as a live link.
 */
export interface MaterialRef {
  kind: string;
  id: string;
  revision?: string | null;
  location_id?: string | null;
  label?: string;
  title?: string;
  status?: "available" | "unavailable" | "unverified";
}

// Note review (workstream D, Task 14). A review runs as a note_review job; the review takes the
// job's ID once it succeeds. Marks anchor to character offsets in the reviewed revision's stored
// text (the Markdown source, or the HTML source for an HTML note).

export type MarkKind = "mistake" | "missed" | "clarity" | "good";

export interface ReviewMark {
  id: string;
  kind: MarkKind;
  start: number;
  end: number;
  message: string;
  suggestion: string | null;
  source_ref: MaterialRef | null;
  disputed: boolean;
  /** The text the mark was made on. */
  quote: string;
  /** True when the note changed and the quoted text is no longer at this span. */
  stale: boolean;
}

export interface NoteReview {
  id: string;
  note_id: string;
  note_revision: string;
  marks: ReviewMark[];
  /** A polished version in the note's format, or null. */
  polished: string | null;
  rubric: string;
  format: "html" | "markdown";
  summary: string | null;
  state: "ready" | "accepted";
  attempt_id: string | null;
  /** The revision created when the owner accepted the polished version. */
  accepted_revision: string | null;
  current_note_revision: string | null;
  against: MaterialRef[];
  created_at: string;
}

export type ReviewJob = Job & { review_id: string };

// Coaching (workstream C, Tasks 10 and 16). Plans are per workspace and local date; opening
// today's plan again returns it unchanged.

export interface Goal {
  id: string;
  workspace_id: string;
  title: string;
  personal: boolean;
  state: "active" | "paused" | "achieved" | "dropped";
  revision: string;
  created_at: string;
  updated_at: string;
}

export interface PlanItem {
  slot: "primary" | "review" | "stretch";
  action_id: string | null;
  recall_ids: string[];
  minutes: number;
  optional: boolean;
}

export interface DailyPlan {
  id: string;
  local_date: string;
  revision: string;
  available_minutes: number;
  action_ids: string[];
  items: PlanItem[];
  /** Accepted work from earlier days, offered for shrink/defer/drop; never carried over. */
  missed: string[];
}

/** A proposed goal change from the weekly check-in; `change` is the goal state it would move to. */
export interface CheckInProposal { id: string; goal_id: string; change: Goal["state"]; reason: string; state: "suggested" | "accepted" | "declined"; decided_at: string | null }

export interface CheckIn {
  note?: string | null;
  id: string;
  week_start: string;
  summary: {
    goals: { goal_id: string; title: string; personal: boolean; state: Goal["state"]; completed: string[]; dropped: string[] }[];
    todos: { completed: string[]; dropped: string[] };
    focus: string[];
  };
  proposals: CheckInProposal[];
  created_at: string;
}

export interface Reminder {
  id: string;
  target_kind: "action" | "routine" | "weekly_checkin" | "morning_prompt";
  target_id: string;
  workspace_id: string | null;
  title: string;
  due_at: string;
  original_due_at: string | null;
  state: "scheduled" | "delivered" | "snoozed" | "skipped" | "missed" | "held" | "withdrawn";
  is_action: boolean;
  channel_refs: Record<string, unknown>;
}

export interface CatchUpItem {
  reminder_id: string;
  target_kind: Reminder["target_kind"];
  target_id: string;
  workspace_id: string | null;
  title: string;
  due_at: string;
  /** When it first showed on the card; it drops off two days later. */
  added_at?: string;
  /** shrink/defer/drop for actions (done with the action routes); open/dismiss for others. */
  options: string[];
}

export interface CatchUpCard { id: string; created_at: string; items: CatchUpItem[] }

export interface ReminderSettings {
  quiet_start: string;
  quiet_end: string;
  max_action_reminders: number;
  browser_notifications: boolean;
  morning_prompt: string | null;
  weekly_checkin_day: number | null;
  weekly_checkin_time: string;
  commission_time: string;
  /** 17:00 or later; null turns the evening summary off. */
  evening_summary_time: string | null;
}

// Learning (workstream D, Tasks 11 and 15). Evidence is never stronger than what was observed;
// nothing in V1 runs code, so nothing is labelled tested.

export type EvidenceType = "self_report" | "artifact_submitted" | "rubric_reviewed" | "execution_checked";

export interface AttemptFeedback {
  id: string;
  attempt_id: string;
  text: string;
  rubric: string | null;
  origin: "model" | "owner" | "rule";
  created_at: string;
  disputed: boolean;
  disputes: { id: string; reason: string; created_at: string }[];
}

export interface Repair {
  id: string;
  workspace_id: string;
  attempt_id: string;
  feedback_id: string;
  title: string;
  prompt: string;
  state: "suggested" | "accepted" | "dismissed";
  created_at: string;
  decided_at: string | null;
}

export interface Attempt {
  id: string;
  workspace_id: string;
  study_session_id: string | null;
  action_id: string | null;
  prompt: string;
  answer: string;
  hints_used: number;
  evidence_type: EvidenceType;
  source_refs: MaterialRef[];
  created_at: string;
  feedback: AttemptFeedback[];
  repair: Repair | null;
  /** The earlier attempt this one improves on (V3), and the attempts that improve on this one. */
  revises_id?: string | null;
  revised_by?: string[];
}

export interface AttemptResult { id: string; evidence_type: EvidenceType; feedback: string | null; repair_action_id: string | null }

export interface RecallItem {
  id: string;
  workspace_id: string;
  question: string;
  answer_hint: string;
  origin: Record<string, unknown>;
  interval_days: number;
  due_on: string | null;
  state: "proposed" | "active" | "dismissed";
  /** V3 adaptive recall: a pinned item keeps its gap; `why` says why it is due. */
  pinned?: boolean;
  retired?: boolean;
  why?: string;
}

export type RecallResult = "right" | "partly" | "wrong";

export type MisconceptionState = "proposed" | "open" | "repairing" | "resolved" | "dismissed";

export interface MisconceptionEvidence {
  kind: "feedback" | "review_mark" | "interview_score";
  id: string;
  attempt_id: string | null;
  quote: string;
  label: string;
  at: string;
}

export interface Misconception {
  id: string;
  workspace_id: string;
  statement: string;
  topic: string;
  state: MisconceptionState;
  origin: "model" | "owner";
  evidence: MisconceptionEvidence[];
  progress: { fixed_days: number; needed_days: number; last_result: ExerciseResult | null };
  created_at: string;
  updated_at: string;
  opened_at: string | null;
  resolved_at: string | null;
}

export type ExerciseFormat = "explain" | "apply" | "spot_mistake" | "compare" | "teach_back";
export type ExerciseResult = "correct" | "partly" | "wrong";

export interface ExerciseMark {
  kind: "mistake" | "missed" | "clarity" | "good";
  quote: string;
  message: string;
}

export interface Exercise {
  id: string;
  workspace_id: string;
  target: { kind: "misconception" | "recall_item"; id: string; label: string };
  format: ExerciseFormat;
  format_label: string;
  state: "preparing" | "ready" | "rejected" | "no_model" | "answered" | "graded" | "retired";
  prompt: string;
  hint: string;
  /** What a correct answer says: only once he has answered. */
  expected: string | null;
  rubric: string[];
  source_ref: MaterialRef | null;
  problem: string | null;
  answer: string | null;
  hints_used: number;
  answered_on: string | null;
  attempt_id: string | null;
  grade_state: "queued" | "ready" | "no_model" | "rejected" | null;
  grade_problem: string | null;
  result: ExerciseResult | null;
  result_origin: "model" | "owner" | null;
  summary: string | null;
  marks: ExerciseMark[];
  created_at: string;
  updated_at: string;
}

/** A short account of a finished study session in one subject (continuity/recaps.py). */
export interface SessionRecap {
  id: string;
  workspace_id: string;
  subject: string;
  started_at: string;
  ended_at: string;
  minutes: number;
  asked: number;
  topics: string[];
  drill: { correct: number; partly: number; wrong: number } | null;
  reviewed: number;
  warm_up_added: number;
  headline: string;
  next_step: string | null;
}

export interface Bookmark {
  resolved: string[];
  difficulty: string | null;
  next_step: string;
  refs: MaterialRef[];
  revision: string;
  origin: string;
  created_at: string;
  workspace_id: string;
}

// Me (workstream D, Task 15).

export interface RoutineItem {
  id: string;
  kind: "eye_break" | "stretch" | "lunch" | "wind_down" | "custom";
  schedule: Record<string, unknown>;
  enabled: boolean;
  title: string;
  revision: string;
}

export interface Practice {
  id: string;
  goal_id: string;
  title: string;
  minutes: number;
  smaller_version: string;
  smaller_minutes: number;
  state: "active" | "paused";
  created_at: string;
}

export interface MentorSuggestion {
  id: string;
  goal_id: string;
  text: string;
  minutes: number;
  smaller_version: string;
  kind: "practice" | "rest";
  state: "suggested" | "accepted" | "skipped" | "done" | "withdrawn";
  local_date: string;
  practice_id: string | null;
  action_id: string | null;
}

export interface Reflection {
  id: string;
  summary: string;
  next_step: string | null;
  personal: boolean;
  care_response: string | null;
  created_at: string;
}

export type WellbeingSignal = "tired" | "pain" | "illness" | "stop";

/** Push notifications (V2 companion). `devices` counts every device with them on. */
export interface PushStatus {
  public_key: string;
  devices: number;
}

export interface PushResult {
  sent: number;
  removed: number;
  failed: number;
}

/** One day's evening summary. Only workspaces with activity appear; nothing counts streaks. */
export interface EveningSummary {
  note?: string | null;
  local_date: string;
  workspaces: EveningSummaryWorkspace[];
  dismissed: boolean;
}

export interface SummaryAction {
  id: string;
  title: string;
  minutes: number;
}

export interface EveningSummaryWorkspace {
  workspace_id: string;
  workspace_title: string;
  done: SummaryAction[];
  moved: SummaryAction[];
  next: SummaryAction | null;
}

// Interview practice (V2 Phase B).

export type InterviewKind = "dsa" | "java_spring" | "lld" | "hld" | "hr" | "screening";
export type QuestionKind = InterviewKind | "unsorted";
export type InterviewLevel = "basic" | "intermediate" | "advanced";

export interface InterviewQuestion {
  id: string;
  kind: QuestionKind;
  topic: string;
  level: InterviewLevel;
  state: "pending" | "approved" | "retired";
  version: number;
  text: string;
  rubric_notes: string;
  reference_notes: string;
  origin: string;
  /** A reworded version from a later import, waiting for a decision. */
  pending_version: { version: number; text: string } | null;
  sources: { source_id: string; name: string; location_id: string }[];
  created_at: string;
  updated_at: string;
}

export type QuestionDecision = "approve" | "retire" | "reject_version" | "separate";

/** The result of an `interview.import` job. */
export interface ImportReport {
  new: number;
  versions: number;
  duplicates: number;
  sources: number;
  items: { question_id: string; outcome: "new" | "version" | "duplicate"; text: string }[];
  model_problems: { source: string; reason: string }[];
  unreadable: string[];
  no_questions_found: string[];
}

export interface InterviewEvent {
  kind: "question" | "hint" | "clarification" | "help" | "pause" | "resume" | "switch" | "end";
  question_id: string | null;
  detail: string;
  at: string;
}

export interface InterviewSession {
  id: string;
  workspace_id: string;
  thread_id: string;
  kind: InterviewKind;
  topic: string | null;
  level: InterviewLevel;
  mode: "interviewer" | "practice" | "retrospective";
  hint_policy: "none" | "on_request" | "guided";
  timebox_minutes: number;
  state: "running" | "paused" | "ended" | "switched_to_tutoring";
  deadline_at: string | null;
  /** Seconds left on the server's clock when this was read. */
  remaining_seconds: number;
  question_count: number;
  question_number: number;
  question: { id: string; text: string } | null;
  hints_used: number;
  events: InterviewEvent[];
  reviewed_session_id: string | null;
  end_reason: string | null;
  created_at: string;
  ended_at: string | null;
}

export interface InterviewScore {
  id: string;
  dimension: string;
  score: number;
  quote: string;
  quote_from: "answer" | "question";
  note: string;
  disputed: boolean;
}

export interface InterviewReview {
  id: string;
  question_id: string;
  question_text: string;
  state: "queued" | "ready" | "rejected" | "no_model" | "unanswered";
  summary: string | null;
  gap: string | null;
  help: { hints: number; clarifications: number; help: number };
  problem: string | null;
  attempt_id: string | null;
  feedback_id: string | null;
  recall_item_id: string | null;
  scores: InterviewScore[];
  updated_at: string;
}

export interface DeliveryQuestion {
  question_id: string; number: number; seconds: number | null; words: number;
  /** Words a minute; null when too little was timed to tell. */
  pace: number | null; fillers: Record<string, number>; filler_rate: number;
  longest_seconds: number | null; notes: string[];
}
/** Pace, filler words and length of spoken (live voice) answers, counted without a model. */
export interface InterviewDelivery {
  questions: DeliveryQuestion[]; seconds: number; pace: number | null; filler_rate: number;
  fillers: Record<string, number>; focus: string[]; caveat: string;
}

export interface InterviewFeedback {
  session_id: string;
  reviews: InterviewReview[];
  delivery?: InterviewDelivery | null;
}

export interface ReadinessDimension {
  dimension: string;
  label: string;
  median: number;
  count: number;
}

export interface ReadinessSummary {
  sessions: number;
  latest_at: string;
  confidence: { label: "not_enough_evidence" | "old" | "recent"; text: string };
  dimensions: ReadinessDimension[];
}

export interface ReadinessItem extends ReadinessSummary {
  kind: InterviewKind;
  title: string;
  topics: (ReadinessSummary & { topic: string })[];
}

export interface ReadinessSuggestion {
  review_id: string;
  session_id: string;
  workspace_id: string;
  kind: InterviewKind;
  retry_question_id: string;
  question_text: string;
  title: string;
  reason: string;
  lowest_score: number;
  material: { kind: string; source_id: string; location_id: string; title: string; heading: string }[];
}

export interface Readiness {
  items: ReadinessItem[];
  suggestions: ReadinessSuggestion[];
  note: string;
}

// Session purpose, explanation preferences, decisions and answer repair (V3 Phase D).

export type IntentionStatus = "open" | "met" | "partly" | "not_met";

export interface Intention {
  thread_id: string;
  workspace_id: string;
  text: string;
  status: IntentionStatus;
  status_text: string;
  created_at: string;
  closed_at: string | null;
}

export interface Tangent {
  id: string;
  workspace_id: string;
  thread_id: string;
  message_id: string | null;
  text: string;
  state: "proposed" | "parked" | "converted" | "dismissed" | "done";
  origin: "owner" | "assistant";
  converted_kind: "todo" | "thread" | null;
  converted_id: string | null;
  created_at: string;
}

export type PreferencePreset = "shorter" | "longer" | "more_examples" | "code_first" | "diagrams" | "analogies" | "step_by_step";

export interface Preference {
  id: string;
  workspace_id: string;
  preset: PreferencePreset | null;
  text: string;
  state: "proposed" | "active" | "dismissed" | "removed";
  origin: "owner" | "assistant";
  message_id: string | null;
  created_at: string;
}

export interface Decision {
  id: string;
  workspace_id: string;
  thread_id: string | null;
  question: string;
  assumptions: { text: string; held: boolean | null }[];
  options: string[];
  chosen: string;
  experiment: string;
  expected: string;
  review_on: string | null;
  review_action_id: string | null;
  outcome: string | null;
  state: "decided" | "reviewed";
  created_at: string;
  reviewed_at: string | null;
}

export interface AnswerRewrite {
  id: string;
  attempt_id: string;
  state: "queued" | "ready" | "no_model" | "rejected";
  /** Whether it came after he tried himself, or because he asked outright. */
  after: "tried" | "asked";
  text: string | null;
  notes: { quote: string; change: string }[];
  problem: string | null;
  created_at: string;
}

// Workshop Partner (V3 Phase E).

export type CheckResult = "met" | "partly" | "not_met";

export interface WorkshopSubmission {
  id: string;
  kind: "paste" | "file" | "diff";
  filename: string | null;
  content: string;
  hints_used: number;
  attempt_id: string | null;
  state: "queued" | "reviewed" | "no_model" | "rejected" | "self_checked";
  results: { index: number; result: CheckResult; quote: string; message: string }[];
  summary: string | null;
  problem: string | null;
  created_at: string;
}

export interface WorkshopStep {
  id: string;
  ordinal: number;
  title: string;
  task: string;
  checks: string[];
  state: "locked" | "current" | "done";
  hints_total: number;
  hints_used: number;
  /** Only the hints he has asked for. */
  hints: { level: string; text: string }[];
  has_reference: boolean;
  /** Hidden (null) until the step is done or he asks. */
  reference: string | null;
  reference_asked: boolean;
  done_at: string | null;
  submissions: WorkshopSubmission[];
}

export interface Workshop {
  id: string;
  workspace_id: string;
  title: string;
  brief: string;
  state: "preparing" | "no_model" | "rejected" | "active" | "finished" | "archived";
  origin: "model" | "owner";
  problem: string | null;
  created_at: string;
  finished_at: string | null;
  steps: WorkshopStep[];
}

// Bounded background preparation (V3 Phase F).

export interface Prepared {
  id: string;
  workspace_id: string;
  goal_id: string;
  goal_title: string | null;
  action_id: string | null;
  action_title: string | null;
  kind: "exercise" | "reference";
  target_id: string;
  target_label: string | null;
  state: "queued" | "ready" | "empty" | "cancelled" | "skipped" | "dismissed";
  reason: string | null;
  result: { exercise_id?: string; source_id?: string; revision?: string; location_id?: string; kind?: string; title?: string; heading?: string; excerpt?: string };
  local_date: string;
  created_at: string;
}

export interface ReturnBriefData {
  workspace_id: string;
  away_days: number;
  last_active_at: string;
  next_step: string | null;
  intentions: { text: string; status_text: string; thread_title: string }[];
  parked: { id: string; text: string }[];
  parked_count: number;
  recall_due: number;
  upcoming: { id: string; title: string; due_at: string | null }[];
  prepared: Prepared[];
}

// Evidence-based look-backs (V3 Phase F).

export interface LookBackFigure {
  key: string;
  label: string;
  /** A count, or for interview dimensions an average out of 4 (null when every score is disputed). */
  value: number | null;
  records: { kind: string; id: string; label: string }[];
  previous?: number | null;
  disputed?: number;
  evidence?: string;
}

export interface LookBack {
  id: string;
  period_start: string;
  period_end: string;
  origin: "owner" | "schedule";
  created_at: string;
  figures: LookBackFigure[];
}
