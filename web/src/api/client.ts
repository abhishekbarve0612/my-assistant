/**
 * Typed wrappers over the `/api/v1` routes (spec §6).
 *
 * Every mutation carries `X-Assistant-Request: 1` and a `request_id`. A mutation that fails before
 * an answer arrives is retried once with the same request ID, so the server can return the stored
 * result instead of applying it twice.
 */

import type {
  Action,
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
  Workspace,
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
  // A bare 404 means the route itself doesn't exist: that part of the backend isn't installed yet.
  if (response.status === 404) return new ApiError({ code: "route_missing", message: "This part of the assistant isn't installed yet." }, 404);
  return new ApiError({ code: "http_error", message: `The assistant server answered ${response.status}.`, retryable: response.status >= 500 }, response.status);
}

export async function request<T>(method: Method, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await send(method, path, body, signal);
  } catch (error) {
    if (signal?.aborted) throw error;
    const replayable = method !== "GET" && typeof body === "object" && body !== null && "request_id" in body;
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

/** Adds a fresh request ID unless the caller is replaying one. */
const mutation = <B extends object>(body: B, requestId = newRequestId()) => ({ ...body, request_id: requestId });

// Foundation routes (on main).

export const getHealth = () => request<Health>("GET", "/health");
export const getAuthSession = () => request<AuthSession>("GET", "/auth/session");
export const login = (passphrase: string) => request<{ ok: true }>("POST", "/auth/login", { passphrase });
export const logout = () => request<{ ok: true }>("POST", "/auth/logout");

export const listWorkspaces = () => request<{ items: Workspace[] }>("GET", "/workspaces").then((r) => r.items);
export const createWorkspace = (title: string, requestId?: string) =>
  request<Workspace>("POST", "/workspaces", mutation({ title }, requestId));
export const listThreads = (workspaceId: string) =>
  request<{ items: Thread[] }>("GET", `/workspaces/${enc(workspaceId)}/threads`).then((r) => r.items);
export const createThread = (workspaceId: string, title: string, role: ThreadRole, requestId?: string) =>
  request<Thread>("POST", `/workspaces/${enc(workspaceId)}/threads`, mutation({ title, role }, requestId));

export const getSettings = () => request<DeliverySettings>("GET", "/settings");
export const patchSettings = (changes: Partial<DeliverySettings>, requestId?: string) =>
  request<DeliverySettings>("PATCH", "/settings", mutation(changes, requestId));

export const getBudgets = () => request<Budgets>("GET", "/budgets");
export const patchBudgets = (limits: { session_limit_usd: string; day_limit_usd: string }, requestId?: string) =>
  request<Budgets>("PATCH", "/budgets", mutation(limits, requestId));
export const getUsage = () => request<UsageDay>("GET", "/usage");

export const getJob = (id: string) => request<Job>("GET", `/jobs/${enc(id)}`);
export const cancelJob = (id: string) => request<Job>("POST", `/jobs/${enc(id)}/cancel`, mutation({}));

// Conversation (workstream A).

export const getMessages = (threadId: string) => request<ThreadMessages>("GET", `/threads/${enc(threadId)}/messages`);
export const createTurn = (threadId: string, text: string, role: ThreadRole, requestId: string) =>
  request<TurnCreated>("POST", `/threads/${enc(threadId)}/turns`, { text, role, request_id: requestId });
export const stopTurn = (turnId: string) =>
  request<{ ok: true; turn_id: string; state: string }>("POST", `/turns/${enc(turnId)}/stop`, mutation({}));

// About me (workstream D).

export const getProfile = () => request<ProfileResponse>("GET", "/profile");
export const putProfile = (
  changes: Partial<Omit<Profile, "revision" | "onboarded_at">>,
  expectedRevision: string,
  options: { completeOnboarding?: boolean; requestId?: string } = {},
) =>
  request<ProfileResponse>("PUT", "/profile", mutation({
    changes,
    expected_revision: expectedRevision,
    ...(options.completeOnboarding ? { complete_onboarding: true } : {}),
  }, options.requestId));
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
) =>
  request<Action>("POST", `/actions/${enc(action.id)}/transitions`, mutation({
    state,
    expected_revision: action.revision,
    ...(changes ? { changes } : {}),
  }));

// Settings that belong to other modules: source folders (B) and calendar (C).

export const listSourceFolders = () => request<{ items: SourceFolder[] }>("GET", "/source-folders").then((r) => r.items);
export const addSourceFolder = (path: string, kind: SourceFolder["kind"]) =>
  request<SourceFolder>("POST", "/source-folders", mutation({ path, kind }));
export const removeSourceFolder = (id: string) =>
  request<{ ok: true }>("DELETE", `/source-folders/${enc(id)}`, mutation({}));
export const scanSourceFolder = (id: string) => request<Job>("POST", `/source-folders/${enc(id)}/scan`, mutation({}));

export const getCalendar = () => request<CalendarStatus>("GET", "/calendar");
export const connectCalendar = () => request<{ auth_url: string }>("POST", "/calendar/connect", mutation({}));
export const disconnectCalendar = () => request<CalendarStatus>("DELETE", "/calendar", mutation({}));

function enc(value: string): string {
  return encodeURIComponent(value);
}
