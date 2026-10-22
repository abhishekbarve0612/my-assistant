/**
 * An in-memory `/api/v1` for tests and for running the client before every backend route has
 * merged (`VITE_FAKE_API=1 npm run dev`). It follows the same contracts as the real routes,
 * including request-ID replay, revisions, and turn events with monotonic sequences.
 */

import type {
  Action,
  AuthSession,
  Budgets,
  CalendarStatus,
  DeliverySettings,
  Message,
  Profile,
  ProfileProposal,
  SourceFolder,
  Thread,
  TurnEvent,
  TurnEventType,
  Workspace,
} from "./contracts";
import { TERMINAL_EVENTS } from "./contracts";

interface FakeTurn {
  id: string;
  threadId: string;
  role: Thread["role"];
  events: TurnEvent[];
  listeners: Set<ReadableStreamDefaultController<Uint8Array>>;
}

/** `network` throws like a lost connection; `missing` answers FastAPI's bare 404 for an absent route. */
interface Failure { status?: number; code?: string; message?: string; network?: boolean; missing?: boolean }

export interface FakeOptions {
  /** "login" simulates a non-loopback bind that needs a passphrase. */
  mode?: AuthSession["mode"];
  /** How a new turn is answered: "auto" streams a demo reply, "manual" waits for emit(). */
  replies?: "auto" | "manual";
  /** Delay between automatic reply chunks, in milliseconds. */
  replyDelayMs?: number;
  onboarded?: boolean;
}

export const FAKE_PASSPHRASE = "correct horse battery staple";

const encoder = new TextEncoder();
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string, details: Record<string, unknown> = {}) =>
  json({ code, message, retryable: false, details }, status);

export class FakeServer {
  readonly options: Required<FakeOptions>;
  authenticated: boolean;
  workspaces: Workspace[] = [];
  threads: Thread[] = [];
  messages: (Message & { thread_id: string })[] = [];
  turns = new Map<string, FakeTurn>();
  settings: DeliverySettings = { directness: "direct", initiative: "within_goals", detail: "brief", language: "english", timezone: "Asia/Kolkata" };
  budgets: Budgets = { session_limit_usd: null, day_limit_usd: null };
  profile: Profile;
  proposals: ProfileProposal[] = [];
  actions: Action[] = [];
  folders: SourceFolder[] = [];
  calendar: CalendarStatus = { connected: false, calendar_name: null };
  /** Every request, for assertions: "POST /threads/t1/turns". */
  log: { method: string; path: string; body: Record<string, unknown> | null }[] = [];
  private receipts = new Map<string, { payload: string; status: number; body: unknown }>();
  private failures = new Map<string, Failure[]>();
  private ids = 0;
  private profileRevision = 0;

  constructor(options: FakeOptions = {}) {
    this.options = { mode: "loopback", replies: "auto", replyDelayMs: 0, onboarded: true, ...options };
    this.authenticated = this.options.mode === "loopback";
    this.profile = {
      work_hours: {}, work_location: {}, routine: {}, weekly_availability: {}, goals: [],
      directness: "direct", language: "english", motivators: [], avoid_topics: [],
      revision: "initial", onboarded_at: this.options.onboarded ? "2026-10-20T03:00:00Z" : null,
    };
  }

  /** Makes the next matching request fail. `key` is "METHOD /path" with the real path. */
  failNext(key: string, failure: Failure) {
    this.failures.set(key, [...(this.failures.get(key) ?? []), failure]);
  }

  requests(method: string, pathPrefix: string) {
    return this.log.filter((r) => r.method === method && r.path.startsWith(pathPrefix));
  }

  nextId(prefix: string) {
    return `${prefix}${++this.ids}`;
  }

  addWorkspace(title: string): Workspace {
    const workspace = { id: this.nextId("w"), title, created_at: this.now() };
    this.workspaces.push(workspace);
    return workspace;
  }

  addThread(workspaceId: string, title: string, role: Thread["role"] = "tutor"): Thread {
    const thread = { id: this.nextId("t"), workspace_id: workspaceId, title, role, created_at: this.now() };
    this.threads.push(thread);
    return thread;
  }

  addMessage(threadId: string, role: Message["role"], text: string, answeredAs: Thread["role"] | null = null): Message {
    const message = { id: this.nextId("m"), thread_id: threadId, role, text, created_at: this.now(), turn_id: null, state: "complete" as const, answered_as: answeredAs };
    this.messages.push(message);
    return message;
  }

  /** Appends a turn event and delivers it to every open event stream for that turn. */
  emit(turnId: string, type: TurnEventType, payload: Record<string, unknown> = {}) {
    const turn = this.turns.get(turnId);
    if (!turn) throw new Error(`no turn ${turnId}`);
    const event: TurnEvent = { turn_id: turnId, seq: turn.events.length + 1, type, payload };
    turn.events.push(event);
    if (type === "completed" || type === "stopped" || type === "error") this.saveReply(turn, type, payload);
    for (const listener of turn.listeners) {
      listener.enqueue(encoder.encode(frame(event)));
      if (TERMINAL_EVENTS.has(type)) listener.close();
    }
    if (TERMINAL_EVENTS.has(type)) turn.listeners.clear();
  }

  /** Closes every open event stream for a turn without a terminal event, like a dropped connection. */
  dropConnections(turnId: string) {
    const turn = this.turns.get(turnId)!;
    for (const listener of turn.listeners) listener.close();
    turn.listeners.clear();
  }

  lastTurn(): FakeTurn | undefined {
    return [...this.turns.values()].at(-1);
  }

  readonly fetch = async (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, "http://fake.local");
    const method = (init.method ?? "GET").toUpperCase();
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const body = typeof init.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : null;
    this.log.push({ method, path: path + url.search, body });
    const failure = this.failures.get(`${method} ${path}`)?.shift();
    if (failure?.network) throw new TypeError("Failed to fetch");
    if (failure?.missing) return json({ detail: "Not Found" }, 404);
    if (failure) return error(failure.status ?? 500, failure.code ?? "http_error", failure.message ?? "Failed.");
    if (method !== "GET" && (init.headers as Record<string, string> | undefined)?.["X-Assistant-Request"] !== "1") {
      return error(403, "forbidden", "This change must come from the assistant app.");
    }
    if (!path.startsWith("/auth") && path !== "/health" && !this.authenticated) {
      return error(401, "unauthenticated", "Sign in to continue.");
    }
    return this.route(method, path, url.searchParams, body);
  };

  private route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Response | Promise<Response> {
    const m = (pattern: RegExp) => path.match(pattern);
    let match: RegExpMatchArray | null;

    if (method === "GET" && path === "/health") return json({ ok: true, provider_mode: "demo" });
    if (method === "GET" && path === "/auth/session") return json({ mode: this.options.mode, authenticated: this.authenticated });
    if (method === "POST" && path === "/auth/login") {
      if (body?.passphrase !== FAKE_PASSPHRASE) return error(401, "unauthenticated", "That passphrase isn't right.");
      this.authenticated = true;
      return json({ ok: true });
    }
    if (method === "POST" && path === "/auth/logout") { this.authenticated = false; return json({ ok: true }); }

    if (path === "/workspaces") {
      if (method === "GET") return json({ items: this.workspaces });
      return this.once(body, "workspace.create", { title: body?.title }, 201, () => this.addWorkspace(String(body?.title ?? "").trim()));
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/threads$/))) {
      const workspaceId = match[1];
      if (!this.workspaces.some((w) => w.id === workspaceId)) return error(404, "not_found", "That workspace was not found.");
      if (method === "GET") return json({ items: this.threads.filter((t) => t.workspace_id === workspaceId) });
      return this.once(body, "thread.create", { workspaceId, title: body?.title, role: body?.role }, 201,
        () => this.addThread(workspaceId, String(body?.title ?? "").trim(), (body?.role as Thread["role"]) ?? "tutor"));
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/actions$/))) {
      const items = this.actions.filter((a) => a.workspace_id === match![1] && (!query.get("state") || a.state === query.get("state")));
      return json({ items });
    }
    if (path === "/actions" && method === "GET") {
      return json({ items: this.actions.filter((a) => !query.get("state") || a.state === query.get("state")) });
    }
    if ((match = m(/^\/actions\/([^/]+)\/transitions$/))) {
      const action = this.actions.find((a) => a.id === match![1]);
      if (!action) return error(404, "not_found", "That action was not found.");
      if (body?.expected_revision !== action.revision) return error(409, "stale_revision", "That item changed.", { current_revision: action.revision });
      Object.assign(action, (body?.changes as object) ?? {}, { state: body?.state, revision: `${action.revision}+` });
      return json(action);
    }

    if (path === "/settings") {
      if (method === "GET") return json(this.settings);
      const { request_id: _ignored, ...changes } = body ?? {};
      return this.once(body, "settings.update", changes, 200, () => (this.settings = { ...this.settings, ...changes }));
    }
    if (path === "/budgets") {
      if (method === "GET") return json(this.budgets);
      const limits = { session_limit_usd: String(body?.session_limit_usd), day_limit_usd: String(body?.day_limit_usd) };
      if (!(Number(limits.session_limit_usd) > 0) || !(Number(limits.day_limit_usd) > 0)) return error(422, "invalid", "A spending limit must be greater than zero.");
      return this.once(body, "budgets.update", limits, 200, () => (this.budgets = limits));
    }
    if (path === "/usage") {
      return json({ day: "2026-10-22", day_limit_usd: this.budgets.day_limit_usd ?? "0", committed_usd: "0", observed_usd: "0", held_usd: "0", in_flight_usd: "0", missing_usage_count: 0, discrepancies: [], price_as_of: "2026-10-01", price_source: "https://example.test/pricing" });
    }

    if ((match = m(/^\/threads\/([^/]+)\/messages$/))) {
      const threadId = match[1];
      if (!this.threads.some((t) => t.id === threadId)) return error(404, "not_found", "That thread was not found.");
      const running = [...this.turns.values()].find((t) => t.threadId === threadId && !t.events.some((e) => TERMINAL_EVENTS.has(e.type)));
      return json({
        items: this.messages.filter((x) => x.thread_id === threadId).map(({ thread_id: _t, ...x }) => x),
        running_turn: running ? { turn_id: running.id, last_seq: running.events.length } : null,
      });
    }
    if ((match = m(/^\/threads\/([^/]+)\/turns$/)) && method === "POST") return this.createTurn(match[1], body);
    if ((match = m(/^\/turns\/([^/]+)\/events$/))) return this.events(match[1], Number(query.get("after_seq") ?? 0));
    if ((match = m(/^\/turns\/([^/]+)\/stop$/))) {
      const turn = this.turns.get(match[1]);
      if (!turn) return error(404, "not_found", "That turn was not found.");
      if (!turn.events.some((e) => TERMINAL_EVENTS.has(e.type))) {
        const text = turn.events.filter((e) => e.type === "text_delta").map((e) => e.payload.text).join("");
        this.emit(turn.id, "stopped", { message_id: text ? this.nextId("m") : null, text, cost: { status: "demo", microusd: 0 } });
      }
      return json({ ok: true, turn_id: turn.id, state: "stopped" });
    }

    if (path === "/profile") {
      if (method === "GET") return json({ profile: this.profile, proposals: this.proposals });
      if (body?.expected_revision !== this.profile.revision) {
        return error(409, "stale_revision", "About me changed in another tab.", { current_revision: this.profile.revision });
      }
      return this.once(body, "profile.put", { changes: body?.changes, complete: body?.complete_onboarding }, 200, () => {
        this.profile = { ...this.profile, ...(body?.changes as object), revision: `p${++this.profileRevision}` };
        if (body?.complete_onboarding) this.profile.onboarded_at = this.now();
        return { profile: this.profile, proposals: this.proposals };
      });
    }
    if ((match = m(/^\/profile\/proposals\/([^/]+)\/(accept|dismiss)$/))) {
      const proposal = this.proposals.find((p) => p.id === match![1]);
      if (!proposal) return error(404, "not_found", "That suggestion was already handled.");
      if (match[2] === "accept") {
        if (body?.expected_revision !== this.profile.revision) return error(409, "stale_revision", "About me changed.", { current_revision: this.profile.revision });
        const value = body && "value" in body ? body.value : proposal.value;
        this.profile = { ...this.profile, [proposal.field]: value, revision: `p${++this.profileRevision}` };
      }
      this.proposals = this.proposals.filter((p) => p !== proposal);
      return json({ profile: this.profile, proposals: this.proposals });
    }

    if (path === "/source-folders") {
      if (method === "GET") return json({ items: this.folders });
      const path_ = String(body?.path ?? "");
      if (!path_.startsWith("/")) return error(422, "invalid", "That folder doesn't exist.");
      if (this.folders.some((f) => f.path === path_)) return error(409, "conflict", "That folder is already listed.");
      return this.once(body, "folder.add", { path: path_, kind: body?.kind }, 201, () => {
        const folder: SourceFolder = { id: this.nextId("f"), path: path_, kind: (body?.kind as SourceFolder["kind"]) ?? "plain", scan_interval_s: 300, workspace_ids: null, last_scan_at: null, status: "scanning", last_report: null };
        this.folders.push(folder);
        return folder;
      });
    }
    if ((match = m(/^\/source-folders\/([^/]+)$/)) && method === "DELETE") {
      this.folders = this.folders.filter((f) => f.id !== match![1]);
      return json({ ok: true });
    }
    if (path === "/calendar") {
      if (method === "GET") return json(this.calendar);
      this.calendar = { connected: false, calendar_name: null };
      return json(this.calendar);
    }
    if (path === "/calendar/connect") return json({ auth_url: "https://accounts.example.test/oauth" });

    return error(404, "not_found", `The fake API has no ${method} ${path}.`);
  }

  private createTurn(threadId: string, body: Record<string, unknown> | null): Response {
    const thread = this.threads.find((t) => t.id === threadId);
    if (!thread) return error(404, "not_found", "That thread was not found.");
    const text = String(body?.text ?? "").trim();
    if (!text) return error(422, "invalid", "Write a message first.");
    const replay = this.replay(body, { threadId, text });
    if (replay) return replay;
    const running = [...this.turns.values()].some((t) => t.threadId === threadId && !t.events.some((e) => TERMINAL_EVENTS.has(e.type)));
    if (running) return error(409, "conflict", "A reply is still being written in this thread.");
    const turn: FakeTurn = { id: this.nextId("turn"), threadId, role: (body?.role as Thread["role"]) ?? thread.role, events: [], listeners: new Set() };
    this.turns.set(turn.id, turn);
    const user = { ...this.addMessage(threadId, "user", text), turn_id: turn.id };
    this.messages[this.messages.length - 1].turn_id = turn.id;
    const result = { turn_id: turn.id, thread_id: threadId, user_message: user, state: "running" };
    this.remember(body, { threadId, text }, 201, result);
    this.emit(turn.id, "accepted");
    if (this.options.replies === "auto") void this.autoReply(turn, text);
    return json(result, 201);
  }

  private async autoReply(turn: FakeTurn, text: string) {
    const words = `Demo reply as your ${turn.role}. You asked: “${text.slice(0, 80)}”. Connect a live model in Settings for real answers.`.split(" ");
    for (const word of words) {
      await new Promise((resolve) => setTimeout(resolve, this.options.replyDelayMs));
      if (turn.events.some((e) => TERMINAL_EVENTS.has(e.type))) return;
      this.emit(turn.id, "text_delta", { text: `${word} ` });
    }
    const full = turn.events.filter((e) => e.type === "text_delta").map((e) => e.payload.text).join("").trim();
    this.emit(turn.id, "completed", { message_id: this.nextId("m"), text: full, cost: { status: "demo", microusd: 0 } });
  }

  private saveReply(turn: FakeTurn, type: string, payload: Record<string, unknown>) {
    const text = String(payload.text ?? "");
    if (!payload.message_id || !text) return;
    this.messages.push({ id: String(payload.message_id), thread_id: turn.threadId, role: "assistant", text, created_at: this.now(), turn_id: turn.id, state: type === "completed" ? "complete" : "partial", answered_as: turn.role });
  }

  private events(turnId: string, afterSeq: number): Response {
    const turn = this.turns.get(turnId);
    if (!turn) return error(404, "not_found", "That turn was not found.");
    const stream = new ReadableStream<Uint8Array>({
      start: (controller) => {
        for (const event of turn.events.filter((e) => e.seq > afterSeq)) controller.enqueue(encoder.encode(frame(event)));
        if (turn.events.some((e) => TERMINAL_EVENTS.has(e.type))) controller.close();
        else turn.listeners.add(controller);
      },
      cancel: () => { /* the client left; the turn keeps running */ },
    });
    return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
  }

  /** Applies a mutation once per request ID; a replay returns the stored result. */
  private once(body: Record<string, unknown> | null, operation: string, payload: unknown, status: number, apply: () => unknown): Response {
    const replay = this.replay(body, payload, operation);
    if (replay) return replay;
    const result = apply();
    this.remember(body, payload, status, result, operation);
    return json(result, status);
  }

  private replay(body: Record<string, unknown> | null, payload: unknown, operation = "turn"): Response | null {
    const requestId = body?.request_id;
    if (typeof requestId !== "string" || !requestId) return error(422, "request_id_required", "This change needs a request ID.");
    const stored = this.receipts.get(`${operation}:${requestId}`);
    if (!stored) return null;
    if (stored.payload !== JSON.stringify(payload)) return error(409, "request_id_conflict", "That request ID was used for something else.");
    return json(stored.body, stored.status);
  }

  private remember(body: Record<string, unknown> | null, payload: unknown, status: number, result: unknown, operation = "turn") {
    this.receipts.set(`${operation}:${body?.request_id}`, { payload: JSON.stringify(payload), status, body: result });
  }

  private now() {
    return new Date(Date.UTC(2026, 9, 22, 4, 0, this.ids)).toISOString();
  }
}

const frame = (event: TurnEvent) => `id: ${event.seq}\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`;

/** Replaces `fetch` for `/api/v1` with a seeded fake, for development without the full backend. */
export function installFakeApi(options: FakeOptions = {}): FakeServer {
  const fake = new FakeServer({ replyDelayMs: 60, ...options });
  const workspace = fake.addWorkspace("Distributed systems");
  const thread = fake.addThread(workspace.id, "Raft leader election");
  fake.addMessage(thread.id, "user", "Why does Raft need randomised election timeouts?");
  fake.addMessage(thread.id, "assistant", "So that two followers rarely time out together. If they did, both would ask for votes, split them, and nobody would win the term.", "tutor");
  fake.addWorkspace("Interview prep");
  fake.proposals.push({ id: "pp1", field: "goals", value: ["Finish the Raft paper this week"], reason: "You said you want to finish the Raft paper before Sunday.", origin_message_id: null, created_at: "2026-10-22T04:00:00Z" });
  fake.actions.push(sampleAction({ workspace_id: workspace.id }));
  const realFetch = globalThis.fetch.bind(globalThis);
  globalThis.fetch = (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    return new URL(url, location.href).pathname.startsWith("/api/v1/") ? fake.fetch(input, init) : realFetch(input, init);
  };
  return fake;
}

export function sampleAction(overrides: Partial<Action> = {}): Action {
  return {
    id: "a1", workspace_id: "w1", kind: "suggestion", goal_id: "g1", title: "Sketch a split-vote timeline",
    reason: "You were unsure what happens when two candidates start an election together.", minutes: 15,
    finish_condition: "A timeline with two candidates and one winner.", smaller_version: "Describe it in three sentences.",
    smaller_minutes: 5, state: "suggested", deferred_until: null, due_at: null, personal: false, refs: [],
    origin_message_id: null, created_by: "assistant", planned_on: null, revision: "r1",
    created_at: "2026-10-22T04:00:00Z", updated_at: "2026-10-22T04:00:00Z", ...overrides,
  };
}
