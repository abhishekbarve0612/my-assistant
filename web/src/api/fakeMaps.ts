import recorded from "./__fixtures__/maps-contract.json";
import type { FakeServer } from "./fake";
import type { DailySession, LearnSession, LearningMap, MapNodeDetail, NodeStatus, StarterMap } from "./maps";

const json = (body: unknown, status = 200) => Response.json(body, { status });
const missing = (what: string) => json({ code: "not_found", message: `That ${what} isn't available.` }, 404);
const STEPS = ["warm_up", "explain", "check", "wrap", "done"] as const;

/** Maps, Learn mode and today's session, replayed from a recorded run of the real server. */
export class FakeMaps {
  seeds: StarterMap[] = structuredClone(recorded.seeds.items) as StarterMap[];
  maps: LearningMap[] = [];
  learn: LearnSession[] = [];
  sessions: DailySession[] = [];
  constructor(private readonly fake: FakeServer) {}

  /** An accepted High-level design map in a workspace, for tests and the demo. */
  addMap(workspaceId: string, state: LearningMap["state"] = "active"): LearningMap {
    const map = { ...(structuredClone(recorded.map) as unknown as LearningMap), id: this.fake.nextId("map"), workspace_id: workspaceId, state };
    this.maps.push(map);
    return map;
  }

  route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Response | null {
    const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
    if (parts[0] === "maps") return this.mapRoute(method, parts, query, body);
    if (parts[0] === "map-nodes") return this.nodeRoute(method, parts, body);
    if (parts[0] === "threads" && parts[2] === "learn") {
      const current = this.learn.find((s) => s.thread_id === parts[1] && s.state === "active") ?? null;
      if (method === "GET" && parts.length === 3) return json({ session: current });
      if (method === "POST" && parts[3] === "end") {
        if (current) { current.state = "ended"; current.ended_at ??= this.fake.now(); }
        return json({ session: current });
      }
    }
    if (parts[0] === "today" && parts[1] === "session") return this.sessionRoute(method, parts, query, body);
    return null;
  }

  private mapRoute(method: string, parts: string[], query: URLSearchParams, body: Record<string, unknown> | null) {
    if (method === "GET" && parts[1] === "seeds") return json({ items: this.seeds });
    if (method === "GET" && parts.length === 1) return json({ items: this.maps.filter((m) => m.workspace_id === query.get("workspace_id") && m.state !== "dismissed").map(({ nodes: _nodes, ...m }) => m) });
    if (method === "POST" && parts[1] === "seed") {
      if (body?.seed !== recorded.map.seed_id) return json({ code: "invalid", message: "This preview has a recorded map only for High-level design. Use the real server for the others." }, 422);
      return this.fake.once(body, "map.seed", { ...body, request_id: undefined }, 201, () => this.addMap(String(body.workspace_id), "proposed"));
    }
    if (method === "POST" && parts[1] === "build") return json({ job_id: this.fake.nextId("job"), state: "queued" }, 202);
    const map = this.maps.find((m) => m.id === parts[1]);
    if (!map) return missing("map");
    if (method === "GET" && parts.length === 2) return json(map);
    if (method === "POST" && (parts[2] === "accept" || parts[2] === "dismiss")) { map.state = parts[2] === "accept" ? "active" : "dismissed"; return json(map); }
    return null;
  }

  private nodeRoute(method: string, parts: string[], body: Record<string, unknown> | null) {
    const map = this.maps.find((m) => m.nodes.some((n) => n.id === parts[1]));
    const node = map?.nodes.find((n) => n.id === parts[1]);
    if (!map || !node) return missing("topic");
    if (method === "GET" && parts.length === 2) {
      const detail = node.key === recorded.node.key ? recorded.node : { linked: [], learner_summary: `Topic: ${node.title}. His status: ${node.status}; the evidence: ${node.evidence.words}.` };
      return json({ ...node, ...(structuredClone(detail) as Partial<MapNodeDetail>), id: node.id, status: node.status, map_id: map.id, workspace_id: map.workspace_id });
    }
    if (method === "POST" && parts[2] === "status") {
      node.status = body?.status as NodeStatus;
      const by = new Map(map.nodes.map((n) => [n.id, n]));
      const done = (n: { status: NodeStatus }) => n.status === "solid" || n.status === "skip";
      const next = map.nodes.find((n) => n.status === "learning") ?? map.nodes.find((n) => !done(n) && n.needs.every((x) => !by.get(x) || done(by.get(x)!)));
      map.next = next ? { id: next.id, title: next.title, why: next.status === "learning" ? "You're learning this now." : "Its prerequisites are done." } : null;
      return json(map);
    }
    if (method === "POST" && parts[2] === "learn") {
      return this.fake.once(body, "learn.start", { node: node.id }, 201, () => {
        const threadId = typeof body?.thread_id === "string" ? body.thread_id : this.fake.addThread(map.workspace_id, `Learn: ${node.title}`, "tutor").id;
        for (const s of this.learn) if (s.thread_id === threadId && s.state === "active") s.state = "ended";
        if (node.status === "new") node.status = "learning";
        const session: LearnSession = { id: this.fake.nextId("learn"), workspace_id: map.workspace_id, thread_id: threadId, node_id: node.id, step: "warm_up", explains: 0, notes: [], state: "active", created_at: this.fake.now(), ended_at: null };
        this.learn.push(session);
        return session;
      });
    }
    return null;
  }

  /** Moves a Learn session on, as the learn_step tool would during a turn. */
  advance(threadId: string) {
    const session = this.learn.find((s) => s.thread_id === threadId && s.state === "active");
    if (session) session.step = STEPS[Math.min(STEPS.indexOf(session.step) + 1, STEPS.length - 1)];
  }

  private sessionRoute(method: string, parts: string[], query: URLSearchParams, body: Record<string, unknown> | null) {
    if (method === "GET" && parts.length === 2) {
      const workspaceId = query.get("workspace_id") ?? this.maps.find((m) => m.state === "active")?.workspace_id ?? this.fake.workspaces[0]?.id;
      if (!workspaceId) return json({ code: "not_found", message: "Make a workspace first." }, 404);
      let session = this.sessions.find((s) => s.workspace_id === workspaceId);
      if (!session) {
        const active = this.maps.find((m) => m.workspace_id === workspaceId && m.state === "active");
        const planned = structuredClone(recorded.today_session) as unknown as DailySession;
        const parts_ = active ? planned.parts.map((p) => (p.kind === "learn" ? { ...p, node_id: active.next?.id ?? p.node_id } : p)) : planned.parts.filter((p) => p.kind === "close");
        session = { ...planned, id: this.fake.nextId("session"), workspace_id: workspaceId, parts: parts_ };
        this.sessions.push(session);
      }
      return json(session);
    }
    const session = this.sessions.find((s) => s.id === parts[2]);
    if (!session) return missing("session");
    if (session.state === "closed") return json({ code: "invalid", message: "Today's session is already closed." }, 422);
    if (parts[3] === "start") session.state = "active";
    else if (parts[3] === "step") {
      if (session.state !== "active") return json({ code: "invalid", message: "Start the session first." }, 422);
      if (body?.done !== session.step) return json({ code: "invalid", message: "That isn't the part you're on." }, 422);
      session.step = Math.min(session.step + 1, session.parts.length - 1);
    } else if (parts[3] === "close") { session.state = "closed"; session.note = String(body?.note ?? ""); session.closed_at = this.fake.now(); }
    else return null;
    return json(session);
  }
}
