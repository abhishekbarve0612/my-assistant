/**
 * Typed wrappers over the `/api/v1` routes (spec §6).
 *
 * Every mutation carries `X-Assistant-Request: 1` and a `request_id`. A mutation that fails before
 * an answer arrives is retried once with the same request ID, so the server can return the stored
 * result instead of applying it twice.
 */

import type {
  SessionRecap,
  Action,
  Attempt,
  AttemptResult,
  Bookmark,
  CatchUpCard,
  CheckIn,
  CheckInProposal,
  DailyPlan,
  EveningSummary,
  Goal,
  MentorSuggestion,
  Practice,
  PushResult,
  PushStatus,
  RecallItem,
  RecallResult,
  Misconception,
  AnswerRewrite,
  Decision,
  Intention,
  IntentionStatus,
  Preference,
  PreferencePreset,
  Tangent,
  Workshop,
  Prepared,
  LookBack,
  ReturnBriefData,
  WorkshopSubmission,
  Exercise,
  ExerciseResult,
  Reflection,
  Reminder,
  ReminderSettings,
  Repair,
  RoutineItem,
  WellbeingSignal,
  IngestionResult,
  LibraryOperation,
  LibraryResult,
  LibraryTree,
  Note,
  MaterialRef,
  NoteReview,
  ReviewJob,
  ReviewMark,
  Source,
  SourceLocation,
  AuthSession,
  Budgets,
  CalendarStatus,
  DeliverySettings,
  Health,
  Job,
  Profile,
  ProfileResponse,
  SourceFolder,
  Thread,
  ThreadMessages,
  ThreadRole,
  TurnCreated,
  UsageDay,
  ResearchSettings,
  MailItem,
  MailStatus,
  CaptureDevice,
  CaptureStudySaved,
  CaptureStudyTrack,
  CapturePayload,
  CaptureSaved,
  UsageTraces,
  Workspace,
  InterviewFeedback,
  InterviewKind,
  InterviewLevel,
  InterviewQuestion,
  InterviewScore,
  InterviewSession,
  QuestionDecision,
  QuestionKind,
  Readiness,
} from "./contracts";
import { ApiError } from "./errors";

export { ApiError } from "./errors";

const BASE = "/api/v1";

/** Dispatched on window whenever a route answers 401, so the app can show the login page. */
export const UNAUTHENTICATED = "assistant:unauthenticated";

/** True when a route answered with FastAPI's bare 404, not a domain `not_found`. */
export const isRouteMissing = (error: unknown): boolean => error instanceof ApiError && error.code === "route_missing";

export const newRequestId = (): string => crypto.randomUUID();

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

async function send(method: Method, path: string, body: unknown, signal?: AbortSignal): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") headers["X-Assistant-Request"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  return fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
    signal,
  });
}

/** Turns any non-2xx response into an ApiError, including FastAPI's own validation errors. */
async function errorFrom(response: Response): Promise<ApiError> {
  let data: unknown = null;
  try { data = await response.json(); } catch { /* not JSON */ }
  if (data && typeof data === "object" && "code" in data && "message" in data) {
    return new ApiError(data as ConstructorParameters<typeof ApiError>[0], response.status);
  }
  if (response.status === 422) return new ApiError({ code: "invalid", message: "Some of that input isn't valid." }, 422);
  // A bare 404 means the route itself doesn't exist.
  if (response.status === 404) return new ApiError({ code: "route_missing", message: "That isn't part of this version of the assistant." }, 404);
  return new ApiError({ code: "http_error", message: `The assistant server answered ${response.status}.`, retryable: response.status >= 500 }, response.status);
}

export async function request<T>(method: Method, path: string, body?: unknown, signal?: AbortSignal, options: { replay?: boolean } = {}): Promise<T> {
  let response: Response;
  try {
    response = await send(method, path, body, signal);
  } catch (error) {
    if (signal?.aborted) throw error;
    const replayable = options.replay !== false && method !== "GET" && typeof body === "object" && body !== null && "request_id" in body;
    if (!replayable) throw offline();
    try { response = await send(method, path, body, signal); } catch { throw offline(); }
  }
  if (!response.ok) {
    const failure = await errorFrom(response);
    if (failure.status === 401) window.dispatchEvent(new Event(UNAUTHENTICATED));
    throw failure;
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function offline(): ApiError {
  return new ApiError({ code: "offline", message: "Can't reach the assistant server.", retryable: true });
}

/** Explicit read-only downloads keep failures inside the app and share session handling. */
export async function requestFile(path: string, accept: string, signal?: AbortSignal): Promise<Blob> {
  let response: Response;
  try { response = await fetch(`${BASE}${path}`, { method: "GET", credentials: "same-origin", headers: { Accept: accept }, signal }); }
  catch (error) { if (signal?.aborted) throw error; throw offline(); }
  if (!response.ok) {
    const failure = await errorFrom(response);
    if (failure.status === 401) window.dispatchEvent(new Event(UNAUTHENTICATED));
    throw failure;
  }
  const blob = await response.blob();
  if (!blob.size || !blob.type.toLowerCase().startsWith(accept)) {
    throw new ApiError({ code: "invalid_download", message: "The server did not return the requested file. Try again." });
  }
  return blob;
}

/** Adds a fresh request ID unless the caller is replaying one. */
const mutation = <B extends object>(body: B, requestId = newRequestId()) => ({ ...body, request_id: requestId });

// Foundation routes (on main).

export const getHealth = () => request<Health>("GET", "/health");
export const getAuthSession = () => request<AuthSession>("GET", "/auth/session");
export const login = (passphrase: string) => request<{ ok: true }>("POST", "/auth/login", { passphrase });
export const logout = async () => {
  try { return await request<{ ok: true }>("POST", "/auth/logout"); }
  finally { window.dispatchEvent(new Event("assistant:audio-clear")); }
};

export const listWorkspaces = () => request<{ items: Workspace[] }>("GET", "/workspaces").then((r) => r.items);
export const createWorkspace = (title: string, requestId?: string) =>
  request<Workspace>("POST", "/workspaces", mutation({ title }, requestId));
export const listThreads = (workspaceId: string) =>
  request<{ items: Thread[] }>("GET", `/workspaces/${enc(workspaceId)}/threads`).then((r) => r.items);
export const createThread = (workspaceId: string, title: string, role: ThreadRole, requestId?: string) =>
  request<Thread>("POST", `/workspaces/${enc(workspaceId)}/threads`, mutation({ title, role }, requestId));

export const getSettings = (signal?: AbortSignal) => request<DeliverySettings>("GET", "/settings", undefined, signal);
export const patchSettings = async (changes: Partial<DeliverySettings>, requestId?: string, signal?: AbortSignal) => {
  const saved = await request<DeliverySettings>("PATCH", "/settings", mutation(changes, requestId), signal);
  window.dispatchEvent(new CustomEvent("assistant:settings-changed", { detail: saved }));
  return saved;
};

export const getBudgets = (signal?: AbortSignal) => request<Budgets>("GET", "/budgets", undefined, signal);
export const patchBudgets = (limits: { session_limit_usd: string; day_limit_usd: string }, requestId?: string, signal?: AbortSignal) =>
  request<Budgets>("PATCH", "/budgets", mutation(limits, requestId), signal);
export const getUsage = () => request<UsageDay>("GET", "/usage");
export const getUsageTraces = (days = 7) => request<UsageTraces>("GET", `/usage/traces?days=${days}`);
export const getResearchSettings = (signal?: AbortSignal) => request<ResearchSettings>("GET", "/research/settings", undefined, signal);
export const patchResearchSettings = (changes: Partial<Pick<ResearchSettings, "mode" | "brave_price_microusd" | "tavily_price_microusd">>, signal?: AbortSignal) =>
  request<ResearchSettings>("PATCH", "/research/settings", changes, signal);

export const getJob = (id: string) => request<Job>("GET", `/jobs/${enc(id)}`);
export const cancelJob = (id: string) => request<Job>("POST", `/jobs/${enc(id)}/cancel`, mutation({}));

// Conversation (workstream A).

export const getMessages = (threadId: string) => request<ThreadMessages>("GET", `/threads/${enc(threadId)}/messages`);
/** `spoken`: said aloud in live voice mode, so the reply is written to be heard; `spokenSeconds`
 * is how long it was said for (interview delivery notes). */
export const createTurn = (threadId: string, text: string, role: ThreadRole, requestId: string, spoken = false, spokenSeconds?: number, rehearsalRevision?: number) =>
  request<TurnCreated>("POST", `/threads/${enc(threadId)}/turns`, { text, role, request_id: requestId, ...(rehearsalRevision === undefined ? {} : { rehearsal_expected_revision: rehearsalRevision }), ...(spoken ? { spoken: true, ...(spokenSeconds ? { spoken_seconds: Math.round(spokenSeconds * 10) / 10 } : {}) } : {}) });
export const stopTurn = (turnId: string) =>
  request<{ ok: true; turn_id: string; state: string }>("POST", `/turns/${enc(turnId)}/stop`, mutation({}));
export const recoverTurn = (turnId: string, mode: "retry" | "continue", requestId: string) =>
  request<TurnCreated>("POST", `/turns/${enc(turnId)}/recover`, { request_id: requestId, mode });

// About me (workstream D).

export const getProfile = () => request<ProfileResponse>("GET", "/profile");
export const putProfile = (
  changes: Partial<Omit<Profile, "revision" | "onboarded_at">>,
  expectedRevision: string,
  options: { completeOnboarding?: boolean; requestId?: string; signal?: AbortSignal } = {},
) =>
  request<ProfileResponse>("PUT", "/profile", mutation({
    changes,
    expected_revision: expectedRevision,
    ...(options.completeOnboarding ? { complete_onboarding: true } : {}),
  }, options.requestId), options.signal);
export const acceptProposal = (id: string, expectedRevision: string, value?: unknown) =>
  request<ProfileResponse>("POST", `/profile/proposals/${enc(id)}/accept`, mutation({
    expected_revision: expectedRevision,
    ...(value === undefined ? {} : { value }),
  }));
export const dismissProposal = (id: string) =>
  request<ProfileResponse>("POST", `/profile/proposals/${enc(id)}/dismiss`, mutation({}));

// Actions (workstream C).

export const listSuggestedActions = (workspaceId?: string) =>
  request<{ items: Action[] }>("GET", workspaceId ? `/workspaces/${enc(workspaceId)}/actions?state=suggested` : "/actions?state=suggested")
    .then((r) => r.items);
export const transitionAction = (
  action: Pick<Action, "id" | "revision">,
  state: Action["state"],
  changes?: Partial<Pick<Action, "title" | "minutes" | "finish_condition">>,
  deferredUntil?: string,
) =>
  request<Action>("POST", `/actions/${enc(action.id)}/transitions`, mutation({
    state,
    expected_revision: action.revision,
    ...(changes ? { changes } : {}),
    ...(deferredUntil ? { deferred_until: deferredUntil } : {}),
  }));
export const listActions = (workspaceId?: string, state?: Action["state"]) =>
  request<{ items: Action[] }>("GET", `${workspaceId ? `/workspaces/${enc(workspaceId)}` : ""}/actions${state ? `?state=${state}` : ""}`).then((r) => r.items);
export const shrinkAction = (action: Pick<Action, "id" | "revision">) =>
  request<Action>("POST", `/actions/${enc(action.id)}/shrink`, mutation({ expected_revision: action.revision }));

// Goals, daily plans, and weekly check-ins (workstream C).

export const listGoals = (workspaceId: string) =>
  request<{ items: Goal[] }>("GET", `/workspaces/${enc(workspaceId)}/goals`).then((r) => r.items);
export const createGoal = (workspaceId: string, title: string, personal: boolean) =>
  request<Goal>("POST", `/workspaces/${enc(workspaceId)}/goals`, mutation({ title, personal }));
export const transitionGoal = (goal: Pick<Goal, "id" | "revision">, state: Goal["state"]) =>
  request<Goal>("POST", `/goals/${enc(goal.id)}/transitions`, mutation({ state, expected_revision: goal.revision }));
/** Opens today's plan: made once per local date, so opening it again returns the same plan. */
export const openTodayPlan = (workspaceId: string) =>
  request<DailyPlan>("POST", `/workspaces/${enc(workspaceId)}/daily-plans`, mutation({}));
/** Saves a new revision of a day's plan for the minutes available. */
export const savePlan = (workspaceId: string, availableMinutes: number, expectedRevision: string | null, localDate?: string) =>
  request<DailyPlan>("POST", `/workspaces/${enc(workspaceId)}/daily-plans`, mutation({
    available_minutes: availableMinutes,
    expected_revision: expectedRevision,
    ...(localDate ? { local_date: localDate } : {}),
  }));
export const openWeeklyCheckIn = () => request<CheckIn>("POST", "/weekly-checkins", mutation({}));
export const getWeeklyCheckIn = (id: string, signal?: AbortSignal) => request<CheckIn>("GET", `/weekly-checkins/${enc(id)}`, undefined, signal);
export const decideCheckInProposal = (checkinId: string, proposalId: string, decision: "accept" | "decline") =>
  request<CheckInProposal>("POST", `/weekly-checkins/${enc(checkinId)}/proposals/${enc(proposalId)}/${decision}`, mutation({}));

// Reminders (workstream C, Task 16).

export const listReminders = (state?: Reminder["state"], signal?: AbortSignal) =>
  request<{ items: Reminder[] }>("GET", `/reminders${state ? `?state=${state}` : ""}`, undefined, signal).then((r) => r.items);
export const getCatchUp = () => request<{ card: CatchUpCard | null }>("GET", "/reminders/catch-up").then((r) => r.card);
export const dismissCatchUp = (cardId: string) => request<unknown>("POST", `/reminders/catch-up/${enc(cardId)}/dismiss`, mutation({}));
/** Takes one item off the catch-up card for good, so it doesn't come back on the next visit. */
export const dismissCatchUpItem = (cardId: string, reminderId: string) =>
  request<unknown>("POST", `/reminders/catch-up/${enc(cardId)}/items/${enc(reminderId)}/dismiss`, mutation({}));
export const getReminderSettings = (signal?: AbortSignal) => request<ReminderSettings>("GET", "/reminders/settings", undefined, signal);
export const patchReminderSettings = (changes: Partial<ReminderSettings>, requestId?: string, signal?: AbortSignal) =>
  request<ReminderSettings>("PATCH", "/reminders/settings", mutation(changes, requestId), signal);

// Learning and continuity (workstream D, Tasks 11 and 15).

export const listAttempts = (workspaceId: string) =>
  request<{ items: Attempt[] }>("GET", `/workspaces/${enc(workspaceId)}/attempts`).then((r) => r.items);
export const recordAttempt = (workspaceId: string, input: { prompt: string; answer: string; hints_used: number; action_id?: string | null }, requestId: string, signal?: AbortSignal) =>
  request<AttemptResult>("POST", `/workspaces/${enc(workspaceId)}/attempts`, mutation(input, requestId), signal);
export const disputeFeedback = (feedbackId: string, reason: string) =>
  request<unknown>("POST", `/attempt-feedback/${enc(feedbackId)}/dispute`, mutation({ reason }));
export const decideRepair = (repairId: string, decision: "accept" | "dismiss") =>
  request<Repair>("POST", `/repairs/${enc(repairId)}/${decision}`, mutation({}));
/** The one-tap useful / not useful signal; the latest tap for a target stands. */
export const sendUsefulness = (targetKind: string, targetId: string, useful: boolean) =>
  request<unknown>("POST", "/feedback", mutation({ target_kind: targetKind, target_id: targetId, useful }));
export const listRecall = (workspaceId: string, state?: RecallItem["state"]) =>
  request<{ items: RecallItem[] }>("GET", `/workspaces/${enc(workspaceId)}/recall-items${state ? `?state=${state}` : ""}`).then((r) => r.items);
export const dueRecall = (workspaceId?: string) =>
  request<{ items: RecallItem[] }>("GET", `/recall-items/due${workspaceId ? `?workspace_id=${enc(workspaceId)}` : ""}`).then((r) => r.items);
/** Queues 3-5 recall questions from one note or source, proposed for the owner's OK. */
export const recallFrom = (workspaceId: string, kind: "note" | "source", id: string) =>
  request<{ job_id: string; state: string }>("POST", `/workspaces/${enc(workspaceId)}/recall-items/from`, mutation({ kind, id }));
export const decideRecall = (itemId: string, decision: "accept" | "dismiss") =>
  request<RecallItem>("POST", `/recall-items/${enc(itemId)}/${decision}`, mutation({}));
export const recordRecall = (itemId: string, passed: boolean, more: { result?: RecallResult; hints?: number; confidence?: "low" | "ok" | "high" } = {}) =>
  request<RecallItem>("POST", `/recall-items/${enc(itemId)}/results`, mutation({ passed, ...more }));
export const recallControl = (itemId: string, control: "pin" | "unpin" | "slow-down" | "retire") =>
  request<RecallItem>("POST", `/recall-items/${enc(itemId)}/${control === "unpin" ? "pin" : control}`,
    mutation(control === "pin" || control === "unpin" ? { pinned: control === "pin" } : {}));

// Misconceptions and exercises (V3 Phase C).
export const listMisconceptions = (workspaceId: string) =>
  request<{ items: Misconception[] }>("GET", `/workspaces/${enc(workspaceId)}/misconceptions`).then((r) => r.items);
export const addMisconception = (workspaceId: string, statement: string, topic: string, requestId?: string) =>
  request<Misconception>("POST", `/workspaces/${enc(workspaceId)}/misconceptions`, mutation({ statement, topic }, requestId));
export const rewordMisconception = (id: string, statement: string, requestId?: string) =>
  request<Misconception>("PATCH", `/misconceptions/${enc(id)}`, mutation({ statement }, requestId));
export const decideMisconception = (id: string, action: "accept" | "dismiss" | "resolve" | "reopen", requestId?: string) =>
  request<Misconception>("POST", `/misconceptions/${enc(id)}/decide`, mutation({ action }, requestId));
export const mergeMisconceptions = (keepId: string, otherId: string, requestId?: string) =>
  request<Misconception>("POST", `/misconceptions/${enc(keepId)}/merge`, mutation({ other_id: otherId }, requestId));
export const requestExercise = (target: Exercise["target"]["kind"], targetId: string, teachBack = false, requestId?: string) =>
  request<Exercise>("POST", target === "misconception" ? `/misconceptions/${enc(targetId)}/exercises` : `/recall-items/${enc(targetId)}/exercises`,
    mutation(target === "misconception" ? { teach_back: teachBack } : {}, requestId));
export const listExercises = (workspaceId: string, filter: { misconception_id?: string; recall_item_id?: string } = {}) => {
  const query = new URLSearchParams(Object.entries(filter).filter(([, v]) => v) as [string, string][]).toString();
  return request<{ items: Exercise[] }>("GET", `/workspaces/${enc(workspaceId)}/exercises${query ? `?${query}` : ""}`).then((r) => r.items);
};
export const getExercise = (id: string) => request<Exercise>("GET", `/exercises/${enc(id)}`);
export const answerExercise = (id: string, answer: string, hintsUsed: number, requestId?: string) =>
  request<Exercise>("POST", `/exercises/${enc(id)}/answer`, mutation({ answer, hints_used: hintsUsed }, requestId));
export const markExercise = (id: string, result: ExerciseResult, requestId?: string) =>
  request<Exercise>("POST", `/exercises/${enc(id)}/self-grade`, mutation({ result }, requestId));
export const retryExercise = (id: string, requestId?: string) =>
  request<Exercise>("POST", `/exercises/${enc(id)}/retry`, mutation({}, requestId));
export const getLatestRecap = () =>
  request<{ recap: SessionRecap | null }>("GET", "/session-recaps/latest").then((r) => r.recap);
export const dismissRecap = (id: string) => request<{ dismissed: boolean }>("POST", `/session-recaps/${enc(id)}/dismiss`, {});
export const getBookmark = (workspaceId: string) =>
  request<{ bookmark: Bookmark | null }>("GET", `/workspaces/${enc(workspaceId)}/bookmark`).then((r) => r.bookmark);

// Me (workstream D, Task 15).

export const listRoutine = (signal?: AbortSignal) => request<{ items: RoutineItem[] }>("GET", "/routine-items", undefined, signal).then((r) => r.items);
export const setRoutineEnabled = (itemId: string, enabled: boolean, requestId?: string, signal?: AbortSignal) =>
  request<RoutineItem>("PATCH", `/routine-items/${enc(itemId)}`, mutation({ enabled }, requestId), signal);
export const listPractices = () => request<{ items: Practice[] }>("GET", "/me/practices").then((r) => r.items);
export const addPractice = (input: Pick<Practice, "goal_id" | "title" | "minutes" | "smaller_version" | "smaller_minutes">) =>
  request<Practice>("POST", "/me/practices", mutation(input));
export const setPracticePaused = (practiceId: string, paused: boolean) =>
  request<Practice>("POST", `/me/practices/${enc(practiceId)}/${paused ? "pause" : "resume"}`, mutation({}));
export const mentorSuggestions = () =>
  request<{ local_date: string; items: MentorSuggestion[] }>("POST", "/me/suggestions", mutation({})).then((r) => r.items);
export const decideSuggestion = (id: string, decision: "accept" | "skip" | "done") =>
  request<MentorSuggestion>("POST", `/me/suggestions/${enc(id)}/${decision}`, mutation({}));
export const reportWellbeing = (kind: WellbeingSignal, goalId?: string | null) =>
  request<unknown>("POST", "/me/signals", mutation({ kind, ...(goalId ? { goal_id: goalId } : {}) }));
export const listReflections = (signal?: AbortSignal) => request<{ items: Reflection[] }>("GET", "/reflections", undefined, signal).then((r) => r.items);
export const addReflection = (message: string, nextStep?: string, requestId?: string, signal?: AbortSignal) =>
  request<Reflection>("POST", "/reflections", mutation({ message, ...(nextStep ? { next_step: nextStep } : {}) }, requestId), signal);

// Settings that belong to other modules: source folders (B) and calendar (C).

export const listSourceFolders = (signal?: AbortSignal) => request<{ items: SourceFolder[] }>("GET", "/source-folders", undefined, signal).then((r) => r.items);
export const addSourceFolder = (path: string, kind: SourceFolder["kind"]) =>
  request<SourceFolder>("POST", "/source-folders", mutation({ path, kind }));
export const removeSourceFolder = (id: string) =>
  request<{ ok: true }>("DELETE", `/source-folders/${enc(id)}`, mutation({}));
export const scanSourceFolder = (id: string) => request<Job>("POST", `/source-folders/${enc(id)}/scan`, mutation({}));

export const getCalendar = () => request<CalendarStatus>("GET", "/calendar");
export const listCaptureDevices = () => request<CaptureDevice[]>("GET", "/capture/devices");
export const addCaptureDevice = (name: string) => request<CaptureDevice & { token: string }>("POST", "/capture/devices", { name });
export const revokeCaptureDevice = (id: string) => request<{ revoked: string }>("DELETE", `/capture/devices/${encodeURIComponent(id)}`);

/** The capture page's calls: a capture token as a bearer header, and never cookies (V4 K). */
async function captureRequest<T>(method: Method, path: string, token: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", Authorization: `Bearer ${token}` };
  if (method !== "GET") headers["X-Assistant-Request"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: "omit" });
  } catch { throw offline(); }
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as T;
}
export const captureWorkspaces = (token: string) => captureRequest<{ id: string; title: string }[]>("GET", "/capture/workspaces", token);
export const captureStudyTracks = (token: string) => captureRequest<CaptureStudyTrack[]>("GET", "/capture/study-tracks", token);
export const saveCapture = (token: string, workspaceId: string, page: CapturePayload, requestId: string) =>
  captureRequest<CaptureSaved>("POST", "/capture", token, { ...page, workspace_id: workspaceId, request_id: requestId });
export const saveStudyCapture = (token: string, trackId: string, page: CapturePayload, requestId: string) =>
  captureRequest<CaptureStudySaved>("POST", "/capture/study", token, { ...page, track_id: trackId, request_id: requestId });

export const getMail = () => request<MailStatus>("GET", "/mail");
export const connectMail = (label: string) => request<{ auth_url: string }>("POST", "/mail/connect", mutation({ label }));
export const setMailLabel = (label: string) => request<MailStatus>("PATCH", "/mail", { label });
export const scanMail = () => request<MailStatus>("POST", "/mail/scan", mutation({}));
export const disconnectMail = (keepTodos: boolean) => request<MailStatus>("DELETE", "/mail", mutation({ keep_todos: keepTodos }));
export const listMailItems = () => request<MailItem[]>("GET", "/mail/items");
export const acceptMailItem = (id: string, workspaceId: string) =>
  request<MailItem>("POST", `/mail/items/${encodeURIComponent(id)}/accept`, mutation({ workspace_id: workspaceId }));
export const dismissMailItem = (id: string) => request<MailItem>("POST", `/mail/items/${encodeURIComponent(id)}/dismiss`);
export const connectCalendar = () => request<{ auth_url: string }>("POST", "/calendar/connect", mutation({}));
export const disconnectCalendar = () => request<CalendarStatus>("DELETE", "/calendar", mutation({}));

// Phone companion (V2): push notifications for this device.
export const getPushStatus = () => request<PushStatus>("GET", "/companion/push");
export const savePushSubscription = (subscription: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
  request<{ subscribed: true }>("POST", "/companion/push-subscriptions", mutation(subscription));
export const removePushSubscription = (endpoint: string) =>
  request<{ removed: number }>("DELETE", "/companion/push-subscriptions", mutation({ endpoint }));
export const sendTestPush = () => request<PushResult>("POST", "/companion/push-test", mutation({}));
export const getEveningSummary = () => request<EveningSummary>("GET", "/companion/evening-summary");
export const dismissEveningSummary = (localDate: string) =>
  request<{ dismissed: true }>("POST", "/companion/evening-summary/dismiss", mutation({ local_date: localDate }));

// Library (workstream B).

export const getLibrary = (workspaceId: string) => request<LibraryTree>("GET", `/workspaces/${enc(workspaceId)}/library`);
export const applyLibraryOperation = (workspaceId: string, operation: LibraryOperation, expectedRevision: string, requestId?: string) =>
  request<LibraryResult>("POST", `/workspaces/${enc(workspaceId)}/library/operations`, mutation({ operation, expected_revision: expectedRevision }, requestId));
export const getNote = (id: string) => request<Note>("GET", `/notes/${enc(id)}`);
/** Sanitised, inert HTML for a sandboxed frame. Never mounted as application markup. */
export const noteViewUrl = (id: string, revision: string) => `${BASE}/notes/${enc(id)}/revisions/${enc(revision)}/view`;
export const noteDownloadUrl = (id: string, revision: string) => `${BASE}/notes/${enc(id)}/revisions/${enc(revision)}/download`;

// Sources (workstream B).

export const listSources = (workspaceId: string, signal?: AbortSignal) =>
  request<{ items: Source[] }>("GET", `/workspaces/${enc(workspaceId)}/sources`, undefined, signal).then((r) => r.items);
export const deleteSource = (id: string, requestId?: string, signal?: AbortSignal) => request<{ ok: true }>("DELETE", `/sources/${enc(id)}`, mutation({}, requestId), signal);
export const getSourceLocation = (sourceId: string, locationId: string, revision?: string | null) =>
  request<SourceLocation>("GET", `/sources/${enc(sourceId)}/locations/${enc(locationId)}${revision ? `?revision=${enc(revision)}` : ""}`);

/** Uploads a file or pasted text. Multipart, so it bypasses the JSON helper but keeps its rules. */
export async function addSource(workspaceId: string, input: { file: File } | { text: string; name?: string }, requestId = newRequestId(), signal?: AbortSignal): Promise<IngestionResult> {
  const form = new FormData();
  form.set("request_id", requestId);
  if ("file" in input) form.set("file", input.file);
  else {
    form.set("text", input.text);
    if (input.name) form.set("name", input.name);
  }
  return postMultipart<IngestionResult>(`/workspaces/${enc(workspaceId)}/sources`, form, signal);
}

export async function postMultipart<T>(path: string, form: FormData, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method: "POST", body: form, credentials: "same-origin", signal, headers: { "X-Assistant-Request": "1", Accept: "application/json" },
    });
  } catch (error) { if (signal?.aborted) throw error; throw offline(); }
  if (!response.ok) {
    const failure = await errorFrom(response);
    if (failure.status === 401) window.dispatchEvent(new Event(UNAUTHENTICATED));
    throw failure;
  }
  return (await response.json()) as T;
}

// Note review (Task 14).

export const requestReview = (noteId: string, against: MaterialRef[] = []) =>
  request<ReviewJob>("POST", `/notes/${enc(noteId)}/reviews`, mutation({ against }));
export const getReview = (noteId: string, reviewId: string, signal?: AbortSignal) => request<NoteReview>("GET", `/notes/${enc(noteId)}/reviews/${enc(reviewId)}`, undefined, signal);
export const acceptReview = (reviewId: string, expectedNoteRevision: string) =>
  request<LibraryResult>("POST", `/reviews/${enc(reviewId)}/accept`, mutation({ expected_note_revision: expectedNoteRevision }));
export const disputeMark = (reviewId: string, markId: string, reason: string) =>
  request<ReviewMark>("POST", `/reviews/${enc(reviewId)}/marks/${enc(markId)}/dispute`, mutation({ reason }));

function enc(value: string): string {
  return encodeURIComponent(value);
}

// Interview practice (V2 Phase B).

export const listQuestions = (filter: { state?: InterviewQuestion["state"]; kind?: QuestionKind } = {}) => {
  const query = new URLSearchParams(Object.entries(filter).filter(([, v]) => v) as [string, string][]).toString();
  return request<{ items: InterviewQuestion[] }>("GET", `/interview/questions${query ? `?${query}` : ""}`).then((r) => r.items);
};
export const addQuestion = (input: { text: string; kind: QuestionKind; topic: string; level: InterviewLevel; rubric_notes?: string; reference_notes?: string }, requestId?: string) =>
  request<InterviewQuestion>("POST", "/interview/questions", mutation(input, requestId));
export const updateQuestion = (id: string, changes: Partial<Pick<InterviewQuestion, "kind" | "topic" | "level" | "text" | "rubric_notes" | "reference_notes">>, requestId?: string) =>
  request<InterviewQuestion>("PATCH", `/interview/questions/${enc(id)}`, mutation(changes, requestId));
export const decideQuestions = (decisions: { question_id: string; action: QuestionDecision }[], requestId?: string) =>
  request<{ questions: InterviewQuestion[] }>("POST", "/interview/questions/decide", mutation({ decisions }, requestId)).then((r) => r.questions);
export const importQuestions = (input: { source_ids?: string[]; folder_id?: string; use_model?: boolean }, requestId?: string) =>
  request<Job>("POST", "/interview/imports", mutation(input, requestId));

export interface StartInterview {
  workspace_id: string;
  kind: InterviewKind;
  level?: InterviewLevel;
  topic?: string | null;
  mode?: InterviewSession["mode"];
  hint_policy?: InterviewSession["hint_policy"];
  timebox_minutes?: number | null;
  include_pending?: boolean;
  question_ids?: string[];
}
export const startInterview = (input: StartInterview, requestId?: string) =>
  request<InterviewSession>("POST", "/interview/sessions", mutation(input, requestId));
export const listInterviews = (workspaceId?: string) =>
  request<{ items: InterviewSession[] }>("GET", `/interview/sessions${workspaceId ? `?workspace_id=${enc(workspaceId)}` : ""}`).then((r) => r.items);
export const getInterview = (id: string, signal?: AbortSignal) => request<InterviewSession>("GET", `/interview/sessions/${enc(id)}`, undefined, signal);
export type InterviewAction = "pause" | "resume" | "next" | "hint" | "switch" | "end";
export const interviewAction = (id: string, action: InterviewAction, requestId?: string, signal?: AbortSignal, replay = true) =>
  request<InterviewSession>("POST", `/interview/sessions/${enc(id)}/${action}`, mutation({}, requestId), signal, { replay });
export const getInterviewFeedback = (id: string) => request<InterviewFeedback>("GET", `/interview/sessions/${enc(id)}/feedback`);
export const retryInterviewFeedback = (id: string, requestId?: string) =>
  request<InterviewFeedback>("POST", `/interview/sessions/${enc(id)}/feedback/retry`, mutation({}, requestId));
export const disputeScore = (scoreId: string, reason: string, requestId?: string) =>
  request<InterviewScore>("POST", `/interview/scores/${enc(scoreId)}/dispute`, mutation({ reason }, requestId));
export const getReadiness = () => request<Readiness>("GET", "/interview/readiness");
export const acceptInterviewSuggestion = (reviewId: string, goalId: string | null, requestId?: string) =>
  request<Action>("POST", "/interview/suggestions/accept", mutation({ review_id: reviewId, goal_id: goalId }, requestId));

// Session purpose, explanation preferences, decisions and answer repair (V3 Phase D).

export const getIntention = (threadId: string) =>
  request<{ intention: Intention | null }>("GET", `/threads/${enc(threadId)}/intention`).then((r) => r.intention);
export const setIntention = (threadId: string, text: string, requestId?: string) =>
  request<Intention>("PUT", `/threads/${enc(threadId)}/intention`, mutation({ text }, requestId));
export const closeIntention = (threadId: string, status: Exclude<IntentionStatus, "open">, requestId?: string) =>
  request<Intention>("POST", `/threads/${enc(threadId)}/intention/close`, mutation({ status }, requestId));
export const listTangents = (workspaceId: string, threadId?: string) =>
  request<{ items: Tangent[] }>("GET", `/workspaces/${enc(workspaceId)}/tangents${threadId ? `?thread_id=${enc(threadId)}` : ""}`).then((r) => r.items);
export const parkTangent = (threadId: string, text: string, messageId: string | null = null, requestId?: string) =>
  request<Tangent>("POST", `/threads/${enc(threadId)}/tangents`, mutation({ text, message_id: messageId }, requestId));
export const decideTangent = (id: string, action: "park" | "dismiss" | "done", requestId?: string) =>
  request<Tangent>("POST", `/tangents/${enc(id)}/decide`, mutation({ action }, requestId));
export const convertTangent = (id: string, to: "todo" | "thread", requestId?: string) =>
  request<Tangent>("POST", `/tangents/${enc(id)}/convert`, mutation({ to }, requestId));

export const listPreferences = (workspaceId: string) =>
  request<{ items: Preference[] }>("GET", `/workspaces/${enc(workspaceId)}/preferences`).then((r) => r.items);
export const addPreference = (workspaceId: string, wish: { preset: PreferencePreset } | { text: string }, requestId?: string) =>
  request<Preference>("POST", `/workspaces/${enc(workspaceId)}/preferences`, mutation(wish, requestId));
export const decidePreference = (id: string, action: "confirm" | "dismiss" | "remove", requestId?: string) =>
  request<Preference>("POST", `/preferences/${enc(id)}/decide`, mutation({ action }, requestId));

export interface NewDecision {
  question: string;
  assumptions: string[];
  options: string[];
  chosen: string;
  experiment?: string;
  expected?: string;
  review_on?: string | null;
  thread_id?: string | null;
}
export const listDecisions = (workspaceId: string, signal?: AbortSignal) =>
  request<{ items: Decision[] }>("GET", `/workspaces/${enc(workspaceId)}/decisions`, undefined, signal).then((r) => r.items);
export const saveDecision = (workspaceId: string, input: NewDecision, requestId?: string, signal?: AbortSignal) =>
  request<Decision>("POST", `/workspaces/${enc(workspaceId)}/decisions`, mutation(input, requestId), signal);
export const reviewDecision = (id: string, outcome: string, assumptionsHeld: boolean[], requestId?: string, signal?: AbortSignal) =>
  request<Decision>("POST", `/decisions/${enc(id)}/review`, mutation({ outcome, assumptions_held: assumptionsHeld }, requestId), signal);

export const reviseAttempt = (attemptId: string, answer: string, hintsUsed: number, requestId?: string, signal?: AbortSignal) =>
  request<Attempt>("POST", `/attempts/${enc(attemptId)}/revisions`, mutation({ answer, hints_used: hintsUsed }, requestId), signal);
export const askRewrite = (attemptId: string, asked: boolean, requestId?: string, signal?: AbortSignal) =>
  request<{ rewrite: AnswerRewrite }>("POST", `/attempts/${enc(attemptId)}/rewrite`, mutation({ asked }, requestId), signal).then((r) => r.rewrite);
export const getRewrite = (attemptId: string, signal?: AbortSignal) =>
  request<{ rewrite: AnswerRewrite | null }>("GET", `/attempts/${enc(attemptId)}/rewrite`, undefined, signal).then((r) => r.rewrite);

// Workshop Partner (V3 Phase E).

export interface NewWorkshop {
  title: string;
  brief?: string;
  /** His own steps; without them the assistant plans it. */
  steps?: { title: string; task: string; checks: string[] }[];
}
export const listWorkshops = (workspaceId: string, signal?: AbortSignal) =>
  request<{ items: Workshop[] }>("GET", `/workspaces/${enc(workspaceId)}/workshops`, undefined, signal).then((r) => r.items);
export const createWorkshop = (workspaceId: string, input: NewWorkshop, requestId?: string, signal?: AbortSignal) =>
  request<Workshop>("POST", `/workspaces/${enc(workspaceId)}/workshops`, mutation(input, requestId), signal);
export const getWorkshop = (id: string, signal?: AbortSignal) => request<Workshop>("GET", `/workshops/${enc(id)}`, undefined, signal);
export const workshopAction = (id: string, action: "retry" | "archive", requestId?: string) =>
  request<Workshop>("POST", `/workshops/${enc(id)}/${action}`, mutation({}, requestId));
export const workshopHint = (stepId: string, requestId?: string) =>
  request<Workshop>("POST", `/workshop-steps/${enc(stepId)}/hint`, mutation({}, requestId));
export const workshopReference = (stepId: string, requestId?: string) =>
  request<Workshop>("POST", `/workshop-steps/${enc(stepId)}/reference`, mutation({}, requestId));
export const submitWorkshopStep = (stepId: string, input: { content: string; kind: WorkshopSubmission["kind"]; filename?: string | null }, requestId?: string) =>
  request<Workshop>("POST", `/workshop-steps/${enc(stepId)}/submissions`, mutation(input, requestId));
export const retryWorkshopReview = (submissionId: string, requestId?: string) =>
  request<Workshop>("POST", `/workshop-submissions/${enc(submissionId)}/retry`, mutation({}, requestId));
export const selfCheckWorkshop = (submissionId: string, met: boolean[], requestId?: string) =>
  request<Workshop>("POST", `/workshop-submissions/${enc(submissionId)}/self-check`, mutation({ met }, requestId));

// Bounded background preparation (V3 Phase F).

export const listPrepared = (workspaceId?: string) =>
  request<{ items: Prepared[] }>("GET", `/preparations${workspaceId ? `?workspace_id=${enc(workspaceId)}` : ""}`).then((r) => r.items);
export const dismissPrepared = (id: string) => request<Prepared>("POST", `/preparations/${enc(id)}/dismiss`, mutation({}));
export const getReturnBrief = (workspaceId: string) =>
  request<{ brief: ReturnBriefData | null }>("GET", `/workspaces/${enc(workspaceId)}/return-brief`).then((r) => r.brief);

// Evidence-based look-backs (V3 Phase F).

export const getLookBackEvery = (signal?: AbortSignal) => request<{ every_days: number }>("GET", "/lookbacks/settings", undefined, signal).then((r) => r.every_days);
export const setLookBackEvery = (everyDays: 0 | 7 | 14 | 30, signal?: AbortSignal) =>
  request<{ every_days: number }>("PUT", "/lookbacks/settings", { every_days: everyDays }, signal).then((r) => r.every_days);
export const listLookBacks = (signal?: AbortSignal) => request<{ items: LookBack[] }>("GET", "/lookbacks", undefined, signal).then((r) => r.items);
export const createLookBack = (days?: 7 | 14 | 30, signal?: AbortSignal) => request<LookBack>("POST", "/lookbacks", { days: days ?? null }, signal);
