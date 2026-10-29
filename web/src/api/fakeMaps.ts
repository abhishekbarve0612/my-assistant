import recorded from "./__fixtures__/maps-contract.json";
import type { FakeServer } from "./fake";
import type { Breakdown, DailySession, GraphDot, GraphEdge, LearnSession, LearningMap, LinkGraph, MapNode, MapNodeDetail, NodeStatus, StarterMap, TopicNoteLink } from "./maps";

const json = (body: unknown, status = 200) => Response.json(body, { status });
const missing = (what: string) => json({ code: "not_found", message: `That ${what} isn't available.` }, 404);
const STEPS = ["warm_up", "explain", "check", "wrap", "done"] as const;

/** Maps, Learn mode and today's session, replayed from a recorded run of the real server. */
export class FakeMaps {
  seeds: StarterMap[] = structuredClone(recorded.seeds.items) as StarterMap[];
  maps: LearningMap[] = [];
  learn: LearnSession[] = [];
  sessions: DailySession[] = [];
  breakdowns: Breakdown[] = [];
  /** Notes made for a topic, by topic id. */
  topicNotes = new Map<string, TopicNoteLink[]>();
  /** Pages the fake web search offers. */
  pages = [1, 2, 3, 4].map((n) => ({ title: `Guide part ${n}`, url: `https://example.com/guide-${n}`, snippet: "A clear walk-through.", saved: false }));
  constructor(private readonly fake: FakeServer) {}

  /** A proposed nested map, as a breakdown and a goal map leave one. */
  addNestedMap(workspaceId: string, state: LearningMap["state"] = "proposed", extra: Partial<LearningMap> = {}): LearningMap {
    const map = { ...(structuredClone(recorded.nested_map) as unknown as LearningMap), id: this.fake.nextId("map"), workspace_id: workspaceId, state, ...extra };
    this.maps.push(map);
    return map;
  }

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
    if (parts[0] === "map-breakdowns") return this.breakdownRoute(method, parts);
    if (parts[0] === "workspaces" && parts[2] === "graph" && method === "GET") return json(this.graph(parts[1], query.get("focus")));
    if (parts[0] === "notes" && parts[2] === "links" && method === "GET") {
      const note = this.fake.nodes.find((x) => x.id === parts[1]);
      if (!note) return missing("note");
      const graph = this.graph(note.workspace_id, `n:${note.id}`);
      const dots = new Map(graph.nodes.map((d) => [d.id, d]));
      const mine = graph.edges.filter((e) => e.source === `n:${note.id}`);
      return json({
        note_id: note.id, graph,
        links: mine.filter((e) => e.kind === "link").map((e) => ({ text: e.label ?? dots.get(e.target)!.label, target: dots.get(e.target) })),
        topics: mine.filter((e) => e.kind === "about" || e.kind === "mentions").map((e) => ({ ...dots.get(e.target), why: e.kind })),
      });
    }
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
    if (method === "POST" && parts[1] === "build") {
      // The fake makes the recorded nested map at once and finishes the job.
      const made = this.addNestedMap(String(body?.workspace_id), "proposed", { made_from: (body?.made_from as LearningMap["made_from"]) ?? "sources", instruction: String(body?.instruction ?? ""), title: String(body?.subject ?? "Map").slice(0, 60) });
      const now = this.fake.now();
      const id = this.fake.nextId("job");
      this.fake.jobs.push({ id, workspace_id: made.workspace_id, kind: "map.build", state: "succeeded", attempts: 1, result: { map_id: made.id }, error: null, created_at: now, updated_at: now });
      return json({ job_id: id, state: "queued" }, 202);
    }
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
    if (method === "GET" && parts.length === 2) return json(this.detail(map, node));
    if (method === "POST" && parts[2] === "breakdown") {
      const made: Breakdown = { ...(structuredClone(recorded.breakdown) as unknown as Breakdown), id: this.fake.nextId("bd"), node_id: node.id, map_id: map.id, state: "proposed", instruction: String(body?.instruction ?? "") };
      this.breakdowns.push(made);
      return json(made, 202); // the fake finishes the breakdown at once
    }
    if (method === "POST" && parts[2] === "pages" && parts[3] === "find") return json({ query: `${node.title} explained`, engine: "searxng", pages: this.pages });
    if (method === "POST" && parts[2] === "pages") {
      const urls = (body?.urls as string[]) ?? [];
      const saved = urls.map((url) => {
        const page = this.pages.find((p) => p.url === url);
        if (page) page.saved = true;
        const source_id = this.fake.nextId("s");
        node.resources.push({ kind: "location", source_id, location_id: "intro", url, title: page?.title ?? url, label: "saved page" });
        return { source_id, name: page?.title ?? url, url };
      });
      node.general = false;
      return json({ saved, failed: [], topic: this.detail(map, node) });
    }
    if (method === "GET" && parts[2] === "notes" && parts[3] === "estimate") {
      const sources = new Set(node.resources.filter((r) => r.kind === "location").map((r) => r.source_id)).size;
      return json(sources ? { ...recorded.topic_estimate, sources } : { sources: 0, needs_pages: true });
    }
    if (method === "POST" && parts[2] === "notes") {
      const made = this.fake.addNote(map.workspace_id, "study_guide", `${node.title}: notes`, `<h1>${node.title}</h1><p>Notes made from the topic's sources.</p>`);
      this.topicNotes.set(node.id, [...(this.topicNotes.get(node.id) ?? []), { id: made.id, title: made.title, kind: "study_guide", href: `/library/notes/${made.id}` }]);
      const now = this.fake.now();
      const job = { id: this.fake.nextId("job"), workspace_id: map.workspace_id, kind: "make_notes", state: "succeeded" as const, attempts: 1, result: { note_id: made.id }, error: null, created_at: now, updated_at: now };
      this.fake.jobs.push(job);
      return json({ job }, 202);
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

  private detail(map: LearningMap, node: MapNode): MapNodeDetail {
    const byId = new Map(map.nodes.map((n) => [n.id, n]));
    const path: { id: string; title: string }[] = [];
    for (let up = node.parent_id; up && byId.has(up) && !path.some((p) => p.id === up); up = byId.get(up)!.parent_id) path.unshift({ id: up, title: byId.get(up)!.title });
    const recordedDetail = node.key === recorded.node.key ? recorded.node : node.key === recorded.nested_node.key ? recorded.nested_node : null;
    const base = recordedDetail ? structuredClone(recordedDetail) as unknown as Partial<MapNodeDetail> : { linked: [], learner_summary: `Topic: ${node.title}. His status: ${node.status}; the evidence: ${node.evidence.words}.` };
    const breakdown = [...this.breakdowns].reverse().find((b) => b.node_id === node.id) ?? null;
    return {
      ...node, ...base, id: node.id, status: node.status, resources: node.resources, related: node.related, children: node.children, parent_id: node.parent_id, depth: node.depth,
      map_id: map.id, workspace_id: map.workspace_id, path, notes: this.topicNotes.get(node.id) ?? [], notes_jobs: [],
      breakdown: breakdown && (breakdown.state === "proposed" || breakdown.state === "building" || breakdown.state === "failed") ? breakdown : null,
    } as MapNodeDetail;
  }

  private breakdownRoute(method: string, parts: string[]) {
    const found = this.breakdowns.find((b) => b.id === parts[1]);
    if (!found) return missing("breakdown");
    if (method === "GET") return json(found);
    if (parts[2] === "dismiss") { found.state = "dismissed"; return json(found); }
    if (parts[2] === "accept" && found.state === "proposed") {
      const map = this.maps.find((m) => m.id === found.map_id)!;
      const parent = map.nodes.find((n) => n.id === found.node_id)!;
      const template = map.nodes.find((n) => !n.children.length)!;
      const kids: MapNode[] = found.children.map((c, i) => ({
        ...structuredClone(template), id: this.fake.nextId("node"), key: c.key, title: c.title, why: c.why, position: parent.position + i + 1,
        parent_id: parent.id, depth: parent.depth + 1, children: [], needs: [], related: [], status: "new", suggestion: null, resources: [], progress: undefined,
      }));
      parent.children = kids.map((k) => k.id);
      map.nodes.splice(map.nodes.indexOf(parent) + 1, 0, ...kids);
      found.state = "accepted";
      this.refresh(map);
      return json(found);
    }
    return null;
  }

  /** Progress, levels and next up again, after a change. */
  private refresh(map: LearningMap) {
    const byId = new Map(map.nodes.map((n) => [n.id, n]));
    const done = (n: MapNode): boolean => n.status === "solid" || n.status === "skip" || (n.children.length > 0 && n.children.every((c) => byId.has(c) && done(byId.get(c)!)));
    const leaves = map.nodes.filter((n) => !n.children.length);
    for (const n of map.nodes) if (n.children.length) {
      const below = (x: MapNode): MapNode[] => x.children.length ? x.children.flatMap((c) => byId.has(c) ? below(byId.get(c)!) : []) : [x];
      const under = below(n);
      n.progress = { done: under.filter(done).length, total: under.length };
    }
    map.topics = map.nodes.length;
    map.levels = 1 + Math.max(0, ...map.nodes.map((n) => n.depth));
    map.progress = { done: leaves.filter(done).length, total: leaves.length };
    const next = map.nodes.find((n) => n.status === "learning" && !n.children.length) ?? leaves.find((n) => !done(n) && n.needs.every((x) => !byId.get(x) || done(byId.get(x)!)));
    map.next = next ? { id: next.id, title: next.title, why: next.status === "learning" ? "You're learning this now." : "Its prerequisites are done." } : null;
  }

  /** The linked graph, worked out from the fake's maps and notes like the server does. */
  graph(workspaceId: string, focus?: string | null): LinkGraph {
    const dots = new Map<string, GraphDot>();
    const edges: GraphEdge[] = [];
    const topics = this.maps.filter((m) => m.workspace_id === workspaceId && m.state === "active").flatMap((m) => m.nodes.map((n) => ({ m, n })));
    for (const { m, n } of topics) dots.set(`t:${n.id}`, { id: `t:${n.id}`, kind: "topic", label: n.title, links: 0, node_id: n.id, map_id: m.id, map_title: m.title, status: n.status, depth: n.depth });
    for (const { n } of topics) {
      if (n.parent_id) edges.push({ source: `t:${n.parent_id}`, target: `t:${n.id}`, kind: "parent" });
      for (const x of n.needs) edges.push({ source: `t:${n.id}`, target: `t:${x}`, kind: "needs" });
      for (const r of n.related) if (n.id < r.id) edges.push({ source: `t:${n.id}`, target: `t:${r.id}`, kind: "related" });
    }
    const notes = this.fake.nodes.filter((x) => x.workspace_id === workspaceId && x.kind !== "folder" && !x.trashed_at);
    for (const note of notes) dots.set(`n:${note.id}`, { id: `n:${note.id}`, kind: "note", label: note.title, links: 0, note_id: note.id, href: `/library/notes/${note.id}`, note_kind: note.kind });
    const name = (t: string) => t.toLowerCase().replace(/[^a-z0-9+#]+/g, " ").trim();
    for (const note of notes) {
      for (const [topicId, made] of this.topicNotes) if (made.some((x) => x.id === note.id)) edges.push({ source: `n:${note.id}`, target: `t:${topicId}`, kind: "about" });
      const content = note.revisions.at(-1)?.content ?? "";
      for (const match of content.matchAll(/\[\[([^\[\]|#\n]{1,160})(?:#[^\[\]|\n]*)?(?:\|([^\[\]\n]{1,160}))?\]\]/g)) {
        const title = match[1].trim();
        const target = notes.find((x) => name(x.title) === name(title)) ? `n:${notes.find((x) => name(x.title) === name(title))!.id}` : topics.find(({ n }) => name(n.title) === name(title)) ? `t:${topics.find(({ n }) => name(n.title) === name(title))!.n.id}` : `m:${name(title)}`;
        if (target.startsWith("m:")) dots.set(target, { id: target, kind: "missing", label: title, links: 0 });
        edges.push({ source: `n:${note.id}`, target, kind: "link", label: (match[2] ?? title).trim() });
      }
    }
    let nodes = [...dots.values()];
    let kept = edges.filter((e) => dots.has(e.source) && dots.has(e.target));
    if (focus) {
      const near = new Set([focus, ...kept.filter((e) => e.source === focus).map((e) => e.target), ...kept.filter((e) => e.target === focus).map((e) => e.source)]);
      nodes = nodes.filter((d) => near.has(d.id));
      kept = kept.filter((e) => near.has(e.source) && near.has(e.target));
    }
    for (const d of nodes) d.links = kept.filter((e) => e.source === d.id || e.target === d.id).length;
    const count = (k: GraphDot["kind"]) => nodes.filter((d) => d.kind === k).length;
    const linked = new Set(kept.flatMap((e) => [e.source, e.target]));
    return { workspace_id: workspaceId, focus: focus ?? null, nodes, edges: kept, counts: { topics: count("topic"), notes: count("note"), sources: count("source"), missing: count("missing"), unlinked: nodes.filter((d) => !linked.has(d.id)).length } };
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
