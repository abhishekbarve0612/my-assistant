/**
 * An in-memory `/api/v1` for tests and for running the client before every backend route has
 * merged (`VITE_FAKE_API=1 npm run dev`). It follows the same contracts as the real routes,
 * including request-ID replay, revisions, and turn events with monotonic sequences.
 */

import type { AuditRun } from './audit';
import type {
  CitedSource,
  CaptureDevice,
  CaptureStudyTrack,
  ResearchSettings,
  MailItem,
  MailStatus,
  UsageTraces,
  Job,
  Action,
  LibraryOperation,
  LibraryTree,
  MarkKind,
  Note,
  NoteReview,
  ReviewMark,
  Source,
  SourceLocation,
  AuthSession,
  Budgets,
  CalendarStatus,
  EveningSummary,
  DeliverySettings,
  Message,
  Profile,
  ProfileProposal,
  SourceFolder,
  Thread,
  TurnEvent,
  Workspace,
} from "./contracts";
import { FakeInterview } from "./fakeInterview";
import { FakeAdaptive } from "./fakeAdaptive";
import { FakeFocus } from "./fakeFocus";
import { FakeWorkshops } from "./fakeWorkshops";
import { FakeLearning } from "./fakeLearning";
import { FakeModels } from "./fakeModels";
import { FakeVoice } from "./fakeVoice";
import { FakeConnections } from "./fakeConnections";
import { FakeJobPreps } from "./fakeJobPreps";
import { FakeDsa } from "./fakeDsa";
import { FakeDebrief } from "./fakeDebrief";
import { FakeLabs } from "./fakeLabs";
import { FakeLearningActivities } from "./fakeLearningActivities";
import { FakeTeachingBoards } from "./fakeTeachingBoards";
import { FakeLearningMissions } from "./fakeLearningMissions";
import { FakePersonalCoaching } from "./fakePersonalCoaching";
import { FakeMaps } from "./fakeMaps";
import { FakeOwnerControls } from "./fakeOwnerControls";
import { FakeStudyCoach } from "./fakeStudyCoach";
import type { DrillState } from "./modes";
import { FakeMaterialWorkflows } from "./fakeMaterialWorkflows";
import { TERMINAL_EVENTS } from "./contracts";
import type { CostReport } from "./costs";

interface FakeTurn {
  id: string;
  threadId: string;
  role: Thread["role"];
  events: TurnEvent[];
  listeners: Set<ReadableStreamDefaultController<Uint8Array>>;
}

/** `network` throws like a lost connection; `missing` answers FastAPI's bare 404 for an absent route. */
interface FakeRevision { id: string; number: number; title: string; author: "owner" | "assistant"; format: "html" | "markdown"; content: string; created_at: string }

interface FakeNode {
  id: string;
  workspace_id: string;
  parent_id: string | null;
  kind: "folder" | "study_guide" | "my_note";
  title: string;
  position: number;
  trashed_at: string | null;
  revisions: FakeRevision[];
}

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
/** An uncompressed P-256 point, shaped like the server's VAPID public key. */
export const FAKE_PUSH_KEY = "BAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8gISIjJCUmJygpKissLS4vMDEyMzQ1Njc4OTo7PD0-P0A";

const encoder = new TextEncoder();
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string, details: Record<string, unknown> = {}) =>
  json({ code, message, retryable: false, details }, status);

export class FakeServer {
  auditRuns: AuditRun[] = [];
  readonly options: Required<FakeOptions>;
  authenticated: boolean;
  workspaces: Workspace[] = [];
  threads: Thread[] = [];
  drills = new Map<string, DrillState>();
  workspaceRules = new Map<string, string[]>();
  threadRules = new Map<string, string[]>();
  messages: (Message & { thread_id: string })[] = [];
  turns = new Map<string, FakeTurn>();
  settings: DeliverySettings = { directness: "direct", initiative: "within_goals", detail: "brief", language: "english", voice: "plain", timezone: "Asia/Kolkata" };
  budgets: Budgets = { session_limit_usd: null, day_limit_usd: null };
  /** What GET /usage/traces returns; tests replace it. */
  research: ResearchSettings = {
    mode: "auto", search_ready: false, tavily_price_microusd: null, brave_price_microusd: null, brave_configured: false, brave_ready: false,
    engines: [
      { name: "searxng", configured: false, free: true, price_microusd: 0, ready: false },
      { name: "tavily", configured: false, free: false, price_microusd: null, ready: false },
      { name: "brave", configured: false, free: false, price_microusd: null, ready: false },
    ],
  };
  traces: UsageTraces = { days: 7, models: { conversation: "demo", background: "demo", light: "demo" }, estimated: true, overall: null, turns: null, by_kind: [], recent: [] };
  costs: CostReport = { days: 30, total_usd: "0.00", by_model: [], lines: [] };
  readonly modelSettings = new FakeModels();
  readonly voice = new FakeVoice();
  readonly connections = new FakeConnections();
  readonly jobPreps = new FakeJobPreps();
  readonly ownerControls = new FakeOwnerControls(this);
  readonly studyCoach = new FakeStudyCoach();
  readonly materialWorkflows = new FakeMaterialWorkflows(this);
  profile: Profile;
  proposals: ProfileProposal[] = [];
  actions: Action[] = [];
  /** Coaching, learning, reminder, and Me records (workstreams C and D). */
  readonly learning: FakeLearning = new FakeLearning(this);
  /** The question bank, interview sessions, feedback, and readiness (V2 Phase B). */
  readonly interview: FakeInterview = new FakeInterview(this);
  readonly dsa: FakeDsa = new FakeDsa(this);
  readonly debrief: FakeDebrief = new FakeDebrief(this);
  readonly labs: FakeLabs = new FakeLabs(this);
  readonly learningActivities: FakeLearningActivities = new FakeLearningActivities(this);
  readonly teachingBoards = new FakeTeachingBoards(this);
  readonly learningMissions = new FakeLearningMissions(this);
  readonly personalCoaching = new FakePersonalCoaching(this);
  /** Learning maps, Learn mode and today's session (whole-app plan R3-R5). */
  readonly maps: FakeMaps = new FakeMaps(this);
  /** Misconceptions and exercises (V3 Phase C). */
  readonly adaptive: FakeAdaptive = new FakeAdaptive(this);
  /** Intentions, tangents, preferences, decisions and answer repair (V3 Phase D). */
  readonly focus: FakeFocus = new FakeFocus(this);
  /** Workshops (V3 Phase E). */
  readonly workshops: FakeWorkshops = new FakeWorkshops(this);
  folders: SourceFolder[] = [];
  calendar: CalendarStatus = { connected: false, calendar_name: null };
  mail: MailStatus = { configured: true, state: "disconnected", label: "Assistant", last_scan_at: null, suggested: 0 };
  mailItems: MailItem[] = [];
  mailScans = 0;
  captureDevices: (CaptureDevice & { token: string; revoked: boolean })[] = [];
  studyCaptureTracks: CaptureStudyTrack[] = [];
  captures: { body: Record<string, unknown>; credentials: RequestCredentials | undefined; cookie: boolean }[] = [];
  pushEndpoints = new Set<string>();
  eveningSummary: EveningSummary = { local_date: "2026-10-22", workspaces: [], dismissed: false };
  pushSent = 0;
  nodes: FakeNode[] = [];
  libraryRevisions = new Map<string, number>();
  sources: (Source & { workspace_id: string })[] = [];
  locations: SourceLocation[] = [];
  reviews: NoteReview[] = [];
  /** The marks the next requested review returns; tests set it. */
  nextReview: { marks: Omit<ReviewMark, "id" | "disputed" | "quote" | "stale">[]; polished: string | null; format?: "html" | "markdown" } | null = null;
  jobs: Job[] = [];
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

  personalThread: Thread | null = null;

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
    const message = { id: this.nextId("m"), thread_id: threadId, ordinal: this.messages.filter((m) => m.thread_id === threadId).length + 1, role, text, created_at: this.now(), turn_id: null, state: "complete" as const, answered_as: answeredAs };
    this.messages.push(message);
    return message;
  }

  /** Appends a turn event and delivers it to every open event stream for that turn. */
  emit(turnId: string, type: TurnEvent["type"], payload: Record<string, unknown> = {}) {
    const turn = this.turns.get(turnId);
    if (!turn) throw new Error(`no turn ${turnId}`);
    const event = { turn_id: turnId, seq: turn.events.length + 1, type, payload } as TurnEvent;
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
    const body = typeof init.body === "string" ? JSON.parse(init.body) as Record<string, unknown>
      : init.body instanceof FormData ? Object.fromEntries(init.body.entries()) as Record<string, unknown> : null;
    this.log.push({ method, path: path + url.search, body });
    const failure = this.failures.get(`${method} ${path}`)?.shift();
    if (failure?.network) throw new TypeError("Failed to fetch");
    if (failure?.missing) return json({ detail: "Not Found" }, 404);
    if (failure) return error(failure.status ?? 500, failure.code ?? "http_error", failure.message ?? "Failed.");
    if (method !== "GET" && (init.headers as Record<string, string> | undefined)?.["X-Assistant-Request"] !== "1") {
      return error(403, "forbidden", "This change must come from the assistant app.");
    }
    if (["/capture", "/capture/workspaces", "/capture/study-tracks", "/capture/study"].includes(path)) {
      const auth = (init.headers as Record<string, string> | undefined)?.Authorization ?? "";
      const device = this.captureDevices.find((d) => !d.revoked && `Bearer ${d.token}` === auth);
      if (!device) return error(401, "unauthenticated", "This capture link was revoked. Set up capture again.");
      if (path === "/capture/workspaces") return json(this.workspaces.map((w) => ({ id: w.id, title: w.title })));
      if (path === "/capture/study-tracks") return json([
        ...this.studyCaptureTracks,
        ...this.studyCoach.data.tracks.filter(track => track.status === "active").map(({ id, title }) => ({ id, title })),
      ]);
      this.captures.push({ body: body ?? {}, credentials: init.credentials, cookie: init.credentials !== "omit" });
      const text = String(body?.text ?? "");
      if (path === "/capture/study") {
        const source = this.studyCoach.addCapture(String(body?.track_id), String(body?.title || "page"), String(body?.url), text.length);
        return json({
          id: source?.id ?? this.nextId("st"), track_id: String(body?.track_id), title: String(body?.title || "page"),
          url: String(body?.url), selection: Boolean(body?.selection), characters: text.length,
        }, 201);
      }
      return json({ source_id: this.nextId("s"), revision: "r1", changed: true, name: String(body?.title || "page"), url: String(body?.url), characters: text.length }, 201);
    }
    if (!path.startsWith("/auth") && path !== "/health" && !this.authenticated) {
      return error(401, "unauthenticated", "Sign in to continue.");
    }
    return this.route(method, path, url.searchParams, body);
  };

  private route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Response | Promise<Response> {
    if (method === "GET" && path === "/audits") return json({ items: this.auditRuns, model_ready: false, paid: false, model: null, workspaces: this.workspaces });
    if (method === 'POST' && /^\/audits\/[^/]+\/read$/.test(path)) {
      const run=this.auditRuns.find(item=>item.id===decodeURIComponent(path.split('/')[2]));
      if(!run)return error(404,'not_found','That audit was not found.');
      run.read=true;return json({id:run.id});
    }
    const board = this.teachingBoards.route(method, path, body); if (board) return board;
    const mission = this.learningMissions.route(method, path, body); if (mission) return mission;
    const personalCoach = this.personalCoaching.route(method, path, body); if (personalCoach) return personalCoach;
    const companion = this.learningActivities.route(method, path, query, body);
    if (companion) return companion;
    if (path === "/labs" || path.startsWith("/labs/")) return this.labs.route(method, path, query, body);
    const mapResponse = this.maps.route(method, path, query, body);
    if (mapResponse) return mapResponse;
    if (path === "/evidence" || path.startsWith("/evidence/") || path === "/debriefs" || path.startsWith("/debriefs/")) return this.debrief.route(method, path, body, query);
    if (path.startsWith("/dsa/")) return this.dsa.route(method, path, query, body);
    const m = (pattern: RegExp) => path.match(pattern);
    let match: RegExpMatchArray | null;

    const studyCoach = this.studyCoach.route(method, path, body);
    if (studyCoach) return studyCoach;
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
      Object.assign(action, (body?.changes as object) ?? {}, { state: body?.state, revision: `${action.revision}+` },
        body?.state === "deferred" ? { deferred_until: body?.deferred_until ?? null } : {});
      return json(action);
    }

    const modelResponse = this.modelSettings.route(method, path, body);
    if (modelResponse) return modelResponse;
    const voiceResponse = this.voice.route(method, path, body);
    if (voiceResponse) return voiceResponse;
    const connectionResponse = this.connections.route(method, path);
    if (connectionResponse) return connectionResponse;
    const jobPrepResponse = this.jobPreps.route(method, path, body);
    if (jobPrepResponse) return jobPrepResponse;
    const materialResponse = this.materialWorkflows.route(method, path, query, body);
    if (materialResponse) return materialResponse;
    if (path === "/me/space" && method === "POST") {
      // The personal space: hidden from the workspace list, one mentor thread.
      this.personalThread ??= this.addThread(this.nextId("personal"), "Me", "mentor");
      return json({ workspace_id: this.personalThread.workspace_id, thread: this.personalThread });
    }
    const ownerResponse = this.ownerControls.route(method, path, query, body);
    if (ownerResponse) return ownerResponse;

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
    if (path === "/research/settings") {
      if (method === "PATCH") Object.assign(this.research, body, body?.mode === "brave" ? { mode: "search" } : {});
      const r = this.research;
      for (const engine of r.engines) {
        if (engine.name === "brave") engine.configured = r.brave_configured;
        if (!engine.free) engine.price_microusd = engine.name === "brave" ? r.brave_price_microusd : r.tavily_price_microusd;
        engine.ready = engine.configured && engine.price_microusd !== null;
      }
      r.brave_ready = r.engines.find((e) => e.name === "brave")!.ready;
      r.search_ready = r.engines.some((e) => e.ready);
      return json({ ...r, engines: r.engines.map((e) => ({ ...e })) });
    }
    if (path === "/usage/costs") {
      const report = { ...this.costs, days: Number(query.get("days") ?? 30) };
      if (query.get("format") === "csv") {
        const columns = ["day", "model", "tier", "calls", "failed_calls", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd", "unpriced_calls"] as const;
        const cell = (value: unknown) => `"${String(value).replaceAll('"', '""')}"`;
        return new Response([columns.join(","), ...report.lines.map((row) => columns.map((key) => cell(row[key])).join(","))].join("\r\n"), { headers: { "Content-Type": "text/csv" } });
      }
      return json(report);
    }
    if (path === "/usage/traces") return json({ ...this.traces, days: Number(query.get("days") ?? 7) });
    if (path === "/usage") {
      return json({ day: "2026-10-22", day_limit_usd: this.budgets.day_limit_usd ?? "0", committed_usd: "0", observed_usd: "0", held_usd: "0", in_flight_usd: "0", missing_usage_count: 0, discrepancies: [], price_as_of: "2026-10-01", price_source: "https://example.test/pricing" });
    }

    if (path === "/modes") return json({ default: "chat", items: [
      { name: "chat", label: "Chat", hint: "Talk it through." },
      { name: "ask", label: "Ask", hint: "Answer only my doubts." },
      { name: "teach", label: "Teach me", hint: "Teach a topic step by step." },
      { name: "drill", label: "Drill me", hint: "Questions one at a time from your material." },
    ] });
    if ((match = m(/^\/threads\/([^/]+)\/drill(\/end)?$/))) {
      const drill = this.drills.get(match[1]);
      if (match[2] && drill) drill.state = "ended";
      return json({ drill: drill ? { ...drill } : null });
    }
    if ((match = m(/^\/threads\/([^/]+)\/mode$/)) && method === "PUT") {
      const thread = this.threads.find((t) => t.id === match![1]);
      if (!thread) return error(404, "not_found", "That thread was not found.");
      if (!["chat", "ask", "teach", "drill"].includes(String(body?.mode))) return error(422, "invalid", "Unknown mode.");
      thread.mode = String(body?.mode);
      return json(thread);
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/rules$/))) {
      if (method === "PUT") this.workspaceRules.set(match[1], (body?.rules as string[]) ?? []);
      return json({ rules: (this.workspaceRules.get(match[1]) ?? []).map((text, i) => ({ id: `r${i}`, text })) });
    }
    if ((match = m(/^\/threads\/([^/]+)\/rules(\/reset)?$/))) {
      const thread = this.threads.find((t) => t.id === match![1]);
      if (!thread) return error(404, "not_found", "That thread was not found.");
      if (match[2]) this.threadRules.delete(thread.id);
      else if (method === "PUT") this.threadRules.set(thread.id, (body?.rules as string[]) ?? []);
      const shared = (this.workspaceRules.get(thread.workspace_id) ?? []).map((text, i) => ({ id: `w${i}`, text }));
      const own = this.threadRules.get(thread.id);
      return json({ override: own !== undefined, rules: own ? own.map((text, i) => ({ id: `t${i}`, text })) : shared, workspace_rules: shared });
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
    if ((match = m(/^\/turns\/([^/]+)\/recover$/)) && method === "POST") return this.recoverTurn(match[1], body);
    if ((match = m(/^\/turns\/([^/]+)\/events$/))) return this.events(match[1], Number(query.get("after_seq") ?? 0));
    if ((match = m(/^\/turns\/([^/]+)\/stop$/))) {
      const turn = this.turns.get(match[1]);
      if (!turn) return error(404, "not_found", "That turn was not found.");
      if (!turn.events.some((e) => TERMINAL_EVENTS.has(e.type))) {
        const text = turn.events.map((e) => (e.type === "text_delta" ? e.payload.text : "")).join("");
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
    if (path === "/capture/devices") {
      if (method === "GET") return json(this.captureDevices.filter((d) => !d.revoked).map(({ token: _t, revoked: _r, ...d }) => d));
      const device = { id: this.nextId("cd"), name: String(body?.name ?? "This device"), created_at: this.now(), last_used_at: null, token: `tok-${this.ids}`, revoked: false };
      this.captureDevices.push(device);
      return json({ ...device, revoked: undefined }, 201);
    }
    if ((match = m(/^\/capture\/devices\/([^/]+)$/)) && method === "DELETE") {
      const device = this.captureDevices.find((d) => d.id === match![1]);
      if (device) device.revoked = true;
      return json({ revoked: match[1] });
    }
    const mailStatus = () => json({ ...this.mail, suggested: this.mailItems.filter((i) => i.state === "suggested").length });
    if (path === "/mail") {
      if (method === "PATCH") this.mail.label = String(body?.label ?? this.mail.label);
      if (method === "DELETE") {
        if (!body?.keep_todos) {
          for (const action of this.actions) if (["accepted", "in_progress", "deferred"].includes(action.state) && this.mailItems.some((item) => item.action_id === action.id)) action.state = "dropped";
        }
        this.mailItems = [];
        this.mail = { ...this.mail, state: "disconnected", last_scan_at: null };
      }
      return mailStatus();
    }
    if (path === "/mail/connect") {
      if (!this.mail.configured) return error(422, "mail_not_configured", "Gmail is not set up yet: add the Google OAuth client file first.");
      this.mail.label = String(body?.label || "Assistant");
      return json({ auth_url: "https://accounts.example.test/oauth?mail" });
    }
    if (path === "/mail/scan") { this.mailScans += 1; return mailStatus(); }
    if (path === "/mail/items") return json(this.mailItems.filter((i) => i.state === "suggested"));
    if ((match = m(/^\/mail\/items\/([^/]+)\/(accept|dismiss)$/))) {
      const item = this.mailItems.find((i) => i.id === match![1]);
      if (!item) return error(404, "not_found", "That suggestion was not found.");
      if (match[2] === "dismiss") item.state = "dismissed";
      else if (item.state === "suggested") { item.state = "accepted"; item.action_id = this.nextId("a"); }
      return json({ ...item });
    }
    if (path === "/companion/push") return json({ public_key: FAKE_PUSH_KEY, devices: this.pushEndpoints.size });
    if (path === "/companion/push-subscriptions") {
      const endpoint = String(body?.endpoint ?? "");
      if (method === "DELETE") return json({ removed: Number(this.pushEndpoints.delete(endpoint)) });
      if (!endpoint.startsWith("https://")) return error(422, "invalid", "A push endpoint is an https address.");
      this.pushEndpoints.add(endpoint);
      return json({ subscribed: true });
    }
    if (path === "/companion/evening-summary") return json(this.eveningSummary);
    if (path === "/companion/evening-summary/dismiss") {
      this.eveningSummary = { ...this.eveningSummary, dismissed: true };
      return json({ local_date: this.eveningSummary.local_date, dismissed: true });
    }
    if (path === "/companion/push-test") {
      this.pushSent += this.pushEndpoints.size;
      return json({ sent: this.pushEndpoints.size, removed: 0, failed: 0 });
    }

    if ((match = m(/^\/workspaces\/([^/]+)\/library$/))) {
      if (!this.workspaces.some((w) => w.id === match![1])) return error(404, "not_found", "That workspace was not found.");
      return json(this.tree(match[1]));
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/library\/operations$/))) return this.libraryOperation(match[1], body);
    if ((match = m(/^\/notes\/([^/]+)$/))) {
      const node = this.nodes.find((n) => n.id === match![1] && n.kind !== "folder");
      return node ? json(this.noteJson(node)) : error(404, "not_found", "That note was not found.");
    }
    if ((match = m(/^\/notes\/([^/]+)\/revisions\/([^/]+)\/(view|download)$/))) {
      const revision = this.nodes.find((n) => n.id === match![1])?.revisions.find((r) => r.id === match![2]);
      if (!revision) return error(404, "not_found", "That revision was not found.");
      return new Response(revision.content, { headers: { "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "sandbox" } });
    }
    if ((match = m(/^\/jobs\/([^/]+)$/))) {
      const job = this.jobs.find((j) => j.id === match![1]);
      return job ? json(job) : error(404, "not_found", "That job was not found.");
    }
    if ((match = m(/^\/notes\/([^/]+)\/reviews$/))) {
      const noteId = match[1];
      if (method === "GET") {
        if (!this.nodes.some((node) => node.id === noteId && node.kind === "my_note")) return error(404, "not_found", "That note was not found.");
        const revision = query.get("revision");
        return json({ items: this.reviews.filter((review) => review.note_id === noteId && (!revision || review.note_revision === revision)).slice().reverse().map((review) => ({
          review_id: review.id, note_revision: review.note_revision,
          job: this.jobs.find((job) => job.id === review.id) ?? null, review,
        })) });
      }
      if (method === "POST") return this.createReview(noteId, body);
      return error(405, "method_not_allowed", "Use GET to read reviews or POST to request one.");
    }
    if ((match = m(/^\/notes\/([^/]+)\/reviews\/([^/]+)$/))) {
      const review = this.reviews.find((r) => r.id === match![2] && r.note_id === match![1]);
      return review ? json(review) : error(404, "not_found", "That review was not found.");
    }
    if ((match = m(/^\/reviews\/([^/]+)\/accept$/))) return this.acceptReview(match[1], body);
    if ((match = m(/^\/reviews\/([^/]+)\/marks\/([^/]+)\/dispute$/))) {
      const review = this.reviews.find((r) => r.id === match![1]);
      const mark = review?.marks.find((x) => x.id === match![2]);
      if (!review || !mark) return error(404, "not_found", "That mark was not found.");
      mark.disputed = true;
      return json(mark);
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/sources$/))) {
      const workspaceId = match[1];
      if (method === "GET") return json({ items: this.sources.filter((x) => x.workspace_id === workspaceId).map(({ workspace_id: _w, ...x }) => x) });
      const file = body?.file instanceof File ? body.file : null;
      const name = file?.name ?? String(body?.name ?? "Pasted text");
      if (file && file.size > 10 * 1024 * 1024) return error(413, "too_large", "Uploads are limited to 10 MiB.");
      const source = { id: this.nextId("s"), workspace_id: workspaceId, kind: (file ? (name.endsWith(".pdf") ? "pdf" : name.endsWith(".md") ? "markdown" : "html") : "text") as Source["kind"], name, folder_id: null, origin: file ? { filename: name } : { pasted: true }, revision: this.nextId("sr"), updated_at: this.now() };
      this.sources.push(source);
      return json({ source_id: source.id, revision: source.revision, changed: true, chunks: 3 }, 201);
    }
    if ((match = m(/^\/sources\/([^/]+)$/)) && method === "DELETE") {
      this.sources = this.sources.filter((x) => x.id !== match![1]);
      return json({ ok: true });
    }
    if ((match = m(/^\/sources\/([^/]+)\/locations$/))) {
      const sourceId = match[1];
      if (!this.sources.some((source) => source.id === sourceId)) return error(404, "not_found", "That source was not found.");
      const revision = query.get("revision");
      return json({ items: this.locations.filter((location) => location.source_id === sourceId && (!revision || location.revision === revision)) });
    }
    if ((match = m(/^\/sources\/([^/]+)\/locations\/([^/]+)$/))) {
      const wanted = query.get("revision");
      const location = this.locations.find((l) => l.source_id === match![1] && l.location_id === match![2] && (!wanted || l.revision === wanted));
      return location ? json(location) : error(404, "not_found", "That place in the source is no longer stored.");
    }
    if ((match = m(/^\/source-folders\/([^/]+)\/scan$/))) {
      const folder = this.folders.find((f) => f.id === match![1]);
      if (!folder) return error(404, "not_found", "That folder was not found.");
      folder.status = "scanning";
      return json({ id: this.nextId("job"), workspace_id: "", kind: "sources.scan_folder", state: "queued", attempts: 0, result: null, error: null, created_at: this.now(), updated_at: this.now() }, 202);
    }

    const interview = this.interview.route(method, path, query, body);
    if (interview) return interview;
    const adaptive = this.adaptive.route(method, path, query, body);
    if (adaptive) return adaptive;
    const focus = this.focus.route(method, path, query, body);
    if (focus) return focus;
    const workshops = this.workshops.route(method, path, query, body);
    if (workshops) return workshops;
    const learning = this.learning.route(method, path, query, body);
    if (learning) return learning;
    return error(404, "not_found", `The fake API has no ${method} ${path}.`);
  }

  /** Adds a note with one revision; returns the node. */
  addNote(workspaceId: string, kind: "study_guide" | "my_note", title: string, content: string, options: { parentId?: string | null; format?: "html" | "markdown" } = {}): FakeNode {
    const node: FakeNode = {
      id: this.nextId("n"), workspace_id: workspaceId, parent_id: options.parentId ?? null, kind, title,
      position: this.siblings(workspaceId, options.parentId ?? null).length, trashed_at: null,
      revisions: [{ id: this.nextId("nr"), number: 1, title, author: kind === "study_guide" ? "assistant" : "owner", format: options.format ?? (kind === "my_note" ? "markdown" : "html"), content, created_at: this.now() }],
    };
    this.nodes.push(node);
    this.bump(workspaceId);
    return node;
  }

  addFolder(workspaceId: string, title: string, parentId: string | null = null): FakeNode {
    const node: FakeNode = { id: this.nextId("d"), workspace_id: workspaceId, parent_id: parentId, kind: "folder", title, position: this.siblings(workspaceId, parentId).length, trashed_at: null, revisions: [] };
    this.nodes.push(node);
    this.bump(workspaceId);
    return node;
  }

  libraryRevision(workspaceId: string) {
    return `lib-${this.libraryRevisions.get(workspaceId) ?? 0}`;
  }

  /** Writes a new revision as if another tab saved it. */
  editElsewhere(noteId: string, content: string) {
    const node = this.nodes.find((n) => n.id === noteId)!;
    const last = node.revisions.at(-1)!;
    node.revisions.push({ ...last, id: this.nextId("nr"), number: last.number + 1, content, created_at: this.now() });
    this.bump(node.workspace_id);
  }

  private bump(workspaceId: string) {
    this.libraryRevisions.set(workspaceId, (this.libraryRevisions.get(workspaceId) ?? 0) + 1);
  }

  private siblings(workspaceId: string, parentId: string | null) {
    return this.nodes.filter((n) => n.workspace_id === workspaceId && n.parent_id === parentId && !n.trashed_at).sort((a, b) => a.position - b.position);
  }

  private href(node: FakeNode) {
    return node.kind === "folder" ? `/library/folders/${node.id}` : `/library/notes/${node.id}`;
  }

  private tree(workspaceId: string): LibraryTree {
    const build = (parentId: string | null): LibraryTree["nodes"] => this.siblings(workspaceId, parentId).map((n) => ({
      id: n.id, kind: n.kind, title: n.title, href: this.href(n), position: n.position, updated_at: n.revisions.at(-1)?.created_at ?? this.now(),
      ...(n.kind === "folder" ? { children: build(n.id) } : {}),
    }));
    const trash = this.nodes.filter((n) => n.workspace_id === workspaceId && n.trashed_at)
      .map((n) => ({ id: n.id, kind: n.kind, title: n.title, trashed_at: n.trashed_at!, notes: n.kind === "folder" ? this.nodes.filter((c) => c.parent_id === n.id).length : 1 }));
    return { revision: this.libraryRevision(workspaceId), nodes: build(null), trash };
  }

  private noteJson(node: FakeNode): Note {
    const current = node.revisions.at(-1)!;
    return {
      id: node.id, workspace_id: node.workspace_id, parent_id: node.parent_id, kind: node.kind as Note["kind"], title: node.title,
      href: this.href(node), trashed: !!node.trashed_at, revision: current.id, revision_number: current.number, current_revision: current.id,
      format: current.format, author: current.author, content: current.content, created_at: node.revisions[0].created_at, updated_at: current.created_at,
      revisions: node.revisions.map(({ id, number, title, author, created_at }) => ({ id, number, title, author, created_at })),
    };
  }

  private libraryOperation(workspaceId: string, body: Record<string, unknown> | null): Response {
    if (!this.workspaces.some((w) => w.id === workspaceId)) return error(404, "not_found", "That workspace was not found.");
    const op = body?.operation as LibraryOperation;
    const replay = this.replay(body, { workspaceId, op }, "library");
    if (replay) return replay;
    if (body?.expected_revision !== this.libraryRevision(workspaceId)) {
      return error(409, "stale_revision", "The library changed since you opened it.", { current_revision: this.libraryRevision(workspaceId) });
    }
    const find = (id: string) => this.nodes.find((n) => n.id === id && n.workspace_id === workspaceId);
    let node: FakeNode | undefined;
    let noteRevision: string | null = null;
    switch (op.type) {
      case "create_folder": node = this.addFolder(workspaceId, op.title, op.parent_id ?? null); break;
      case "create_note": node = this.addNote(workspaceId, op.kind, op.title, op.html ?? op.markdown ?? "", { parentId: op.parent_id ?? null, format: op.html !== undefined ? "html" : "markdown" }); noteRevision = node.revisions[0].id; break;
      case "edit_note": {
        node = find(op.note_id);
        if (!node) return error(404, "not_found", "That note was not found.");
        const last = node.revisions.at(-1)!;
        if (op.expected_note_revision !== last.id) return error(409, "stale_revision", "This note changed since you opened it.", { current_note_revision: last.id });
        node.revisions.push({ id: this.nextId("nr"), number: last.number + 1, title: op.title ?? node.title, author: "owner", format: op.html !== undefined ? "html" : "markdown", content: op.html ?? op.markdown ?? "", created_at: this.now() });
        if (op.title) node.title = op.title;
        noteRevision = node.revisions.at(-1)!.id;
        this.bump(workspaceId);
        break;
      }
      case "rename": node = find(op.node_id); if (node) { node.title = op.title; this.bump(workspaceId); } break;
      case "move": node = find(op.node_id); if (node) { node.parent_id = op.parent_id ?? null; node.position = op.position ?? this.siblings(workspaceId, node.parent_id).length; this.bump(workspaceId); } break;
      case "reorder": {
        node = find(op.node_id);
        if (node) {
          const siblings = this.siblings(workspaceId, node.parent_id).filter((n) => n !== node);
          siblings.splice(op.position, 0, node);
          siblings.forEach((n, i) => { n.position = i; });
          this.bump(workspaceId);
        }
        break;
      }
      case "trash": node = find(op.node_id); if (node) { node.trashed_at = this.now(); this.bump(workspaceId); } break;
      case "restore": node = find(op.node_id); if (node) { node.trashed_at = null; this.bump(workspaceId); } break;
    }
    if (!node) return error(404, "not_found", "That item was not found.");
    const result = { id: node.id, library_revision: this.libraryRevision(workspaceId), note_revision: noteRevision, href: this.href(node), notice: "Saved." };
    this.remember(body, { workspaceId, op }, 201, result, "library");
    return json(result, 201);
  }

  private createReview(noteId: string, body: Record<string, unknown> | null): Response {
    const node = this.nodes.find((n) => n.id === noteId);
    if (!node || node.kind !== "my_note") return error(404, "not_found", "That note was not found.");
    const replay = this.replay(body, { noteId }, "review");
    if (replay) return replay;
    const last = node.revisions.at(-1)!;
    const script = this.nextReview ?? { marks: [], polished: null };
    const id = this.nextId("rv");
    const now = this.now();
    // The review takes the job's ID; the fake finishes the job at once.
    const job: Job = { id, workspace_id: node.workspace_id, kind: "note_review", state: "succeeded", attempts: 1, result: { review_id: id }, error: null, created_at: now, updated_at: now };
    this.jobs.push(job);
    this.reviews.push({
      id, note_id: noteId, note_revision: last.id, state: "ready", format: script.format ?? last.format,
      marks: script.marks.map((mark, i) => ({ ...mark, id: `mk${i + 1}`, disputed: false, quote: last.content.slice(mark.start, mark.end), stale: false })),
      polished: script.polished, summary: null, attempt_id: null, current_note_revision: last.id, against: [],
      rubric: "Accuracy against the study guide; missing key points; clarity of wording.", accepted_revision: null, created_at: now,
    });
    const result = { ...job, review_id: id };
    this.remember(body, { noteId }, 202, result, "review");
    return json(result, 202);
  }

  private acceptReview(reviewId: string, body: Record<string, unknown> | null): Response {
    const review = this.reviews.find((r) => r.id === reviewId);
    if (!review) return error(404, "not_found", "That review was not found.");
    if (review.state === "accepted") return error(409, "conflict", "You already accepted this review's polished version.");
    if (!review.polished) return error(400, "invalid", "This review has no polished version to accept.");
    const node = this.nodes.find((n) => n.id === review.note_id)!;
    const last = node.revisions.at(-1)!;
    if (body?.expected_note_revision !== review.note_revision || last.id !== review.note_revision) {
      return error(409, "stale_revision", "The note changed since this review, so its polished version would undo your edits.", { current_note_revision: last.id });
    }
    node.revisions.push({ id: this.nextId("nr"), number: last.number + 1, title: node.title, author: "owner", format: review.format, content: review.polished, created_at: this.now() });
    review.state = "accepted";
    review.accepted_revision = node.revisions.at(-1)!.id;
    this.bump(node.workspace_id);
    return json({ id: node.id, library_revision: this.libraryRevision(node.workspace_id), note_revision: review.accepted_revision, href: this.href(node), notice: "Saved." });
  }

  private createTurn(threadId: string, body: Record<string, unknown> | null): Response {
    const thread = this.threads.find((t) => t.id === threadId);
    if (!thread) return error(404, "not_found", "That thread was not found.");
    const text = String(body?.text ?? "").trim();
    if (!text) return error(422, "invalid", "Write a message first.");
    const role = body?.role as Thread["role"] | undefined;
    if ((role === "interviewer" || thread.role === "interviewer") && role && role !== thread.role) {
      return error(422, "invalid", "An interview thread answers only as the interviewer.");
    }
    const replay = this.replay(body, { threadId, text });
    if (replay) return replay;
    const refused = this.interview.beforeTurn(threadId);
    if (refused) return refused;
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
    const full = turn.events.map((e) => (e.type === "text_delta" ? e.payload.text : "")).join("").trim();
    this.emit(turn.id, "completed", { message_id: this.nextId("m"), text: full, cost: { status: "demo", microusd: 0 } });
  }

  private saveReply(turn: FakeTurn, type: string, payload: Record<string, unknown>) {
    const text = String(payload.text ?? "");
    const failed = type === "error";
    const limited = typeof payload.limited_by === "string" ? payload.limited_by : null;
    this.messages.push({ id: String(payload.message_id ?? this.nextId("m")), thread_id: turn.threadId, role: "assistant", text, created_at: this.now(), turn_id: turn.id, state: type === "completed" ? "complete" : "partial", answered_as: turn.role,
      turn_state: failed ? "failed" : type === "stopped" ? "stopped" : "completed", limited_by: limited,
      error: failed ? { code: String(payload.code ?? "provider_error"), message: String(payload.message ?? "The reply failed."), retryable: !!payload.retryable } : null,
      recovery: failed || type === "stopped" || limited ? { turn_id: turn.id, mode: text ? "continue" : "retry" } : null,
      ...(Array.isArray(payload.sources) ? { sources: payload.sources as CitedSource[] } : {}),
    });
  }

  private recoverTurn(turnId: string, body: Record<string, unknown> | null): Response {
    const payload = { turnId, mode: body?.mode };
    const replay = this.replay(body, payload, "turn.recover");
    if (replay) return replay;
    const original = this.turns.get(turnId);
    if (!original) return error(404, "not_found", "That reply was not found.");
    const last = [...this.turns.values()].filter(item => item.threadId === original.threadId).at(-1);
    const reply = this.messages.find(item => item.turn_id === turnId && item.role === "assistant");
    if (last !== original || !reply?.recovery || reply.recovery.mode !== body?.mode) return error(409, "conflict", "This reply changed; reload the conversation.");
    const user = [...this.messages].reverse().find(item => item.thread_id === original.threadId && item.role === "user");
    if (!user) return error(409, "conflict", "The original message is unavailable.");
    reply.recovery = null;
    const turn: FakeTurn = { id: this.nextId("turn"), threadId: original.threadId, role: original.role, events: [], listeners: new Set() };
    this.turns.set(turn.id, turn);
    const result = { turn_id: turn.id, thread_id: turn.threadId, user_message: user, state: "running" };
    this.remember(body, payload, 201, result, "turn.recover");
    this.emit(turn.id, "accepted");
    if (this.options.replies === "auto") void this.autoReply(turn, user.text);
    return json(result, 201);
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
  once(body: Record<string, unknown> | null, operation: string, payload: unknown, status: number, apply: () => unknown): Response {
    const replay = this.replay(body, payload, operation);
    if (replay) return replay;
    const result = apply();
    this.remember(body, payload, status, result, operation);
    return json(result, status);
  }

  replay(body: Record<string, unknown> | null, payload: unknown, operation = "turn"): Response | null {
    const requestId = body?.request_id;
    if (typeof requestId !== "string" || !requestId) return error(422, "request_id_required", "This change needs a request ID.");
    const stored = this.receipts.get(`${operation}:${requestId}`);
    if (!stored) return null;
    if (stored.payload !== JSON.stringify(payload)) return error(409, "request_id_conflict", "That request ID was used for something else.");
    return json(stored.body, stored.status);
  }

  remember(body: Record<string, unknown> | null, payload: unknown, status: number, result: unknown, operation = "turn") {
    this.receipts.set(`${operation}:${body?.request_id}`, { payload: JSON.stringify(payload), status, body: result });
  }

  now() {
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

export const markOf = (kind: MarkKind, start: number, end: number, message: string, extra: Partial<ReviewMark> = {}) =>
  ({ kind, start, end, message, suggestion: null, source_ref: null, ...extra });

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
