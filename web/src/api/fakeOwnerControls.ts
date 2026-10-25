import type { FakeServer } from "./fake";
import type { MemoryRecord, MemorySettings } from "./mentorTypes";
import type { MemoryProposal } from "./memoryProposals";

const failure = (message: string, status = 422) => Response.json({ code: status === 404 ? "not_found" : "invalid", message }, { status });

/** Synthetic owner records for the UI preview; production uses the real owner-scoped API. */
export class FakeOwnerControls {
  records: MemoryRecord[] = [];
  proposals: MemoryProposal[] = [];
  settings: MemorySettings = { memory_enabled: true, personal_in_learning: false };
  constructor(private readonly fake: FakeServer) {}

  route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Response | null {
    if (path.startsWith("/ide/links/for/") && method === "GET") return Response.json({ link: null });
    if (path === "/ide/devices" && method === "GET") return Response.json([]);
    if (path === "/ide/settings" && method === "GET") return Response.json({ nudges: true, stuck_minutes: 5, hourly_cap: 3, excludes: [], keep_days: 30 });
    if (path === "/memory-proposals" && method === "GET") return Response.json({ items: this.proposals });
    const proposalAction = path.match(/^\/memory-proposals\/([^/]+)\/(accept|dismiss)$/);
    if (proposalAction && method === "POST") {
      const proposal = this.proposals.find((p) => p.id === proposalAction[1]);
      if (!proposal) return Response.json({ code: "conflict", message: "This proposal is no longer awaiting a decision." }, { status: 409 });
      this.proposals = this.proposals.filter((p) => p.id !== proposal.id);
      if (proposalAction[2] === "dismiss") return Response.json({ id: proposal.id, state: "dismissed" });
      const record = { id: `memory-${proposal.id}`, workspace_id: proposal.workspace_id, text: typeof body?.text === "string" ? body.text : proposal.text, personal: proposal.personal, kind: proposal.kind, revision: "r1" };
      this.records.push(record); return Response.json(record);
    }
    if (path === "/me/space" && method === "GET") return Response.json({ space: null });
    if (path === "/memory" && method === "GET") {
      const workspace = query.get("workspace_id");
      return Response.json({ items: this.records.filter((record) => !workspace || record.workspace_id === workspace) });
    }
    if (path === "/memory-settings") {
      if (method === "GET") return Response.json(this.settings);
      if (method === "PATCH") {
        for (const key of ["memory_enabled", "personal_in_learning"] as const) {
          if (typeof body?.[key] === "boolean") this.settings[key] = body[key] as boolean;
        }
        return Response.json(this.settings);
      }
    }
    const memory = path.match(/^\/memory\/([^/]+)$/);
    if (memory) {
      const record = this.records.find((item) => item.id === memory[1]);
      if (!record) return failure("That memory was not found.", 404);
      if (method === "PATCH") {
        if (body?.expected_revision !== record.revision) return Response.json({ code: "stale_revision", message: "This memory changed. Reload it before correcting it." }, { status: 409 });
        const text = typeof body.text === "string" ? body.text.trim() : "";
        if (!text || text.length > 1000) return failure("Use between 1 and 1,000 characters.");
        Object.assign(record, { text, revision: `${record.revision}+1` });
        return Response.json(record);
      }
      if (method === "DELETE") {
        this.records = this.records.filter((item) => item.id !== record.id);
        return Response.json({ ok: true });
      }
    }
    if (path === "/exports" && method === "POST") return failure("Downloads need the running backend. This preview has no personal records to export.");
    if (path !== "/deletions" || method !== "POST") return null;
    const id = body?.target_id;
    const kind = body?.target_kind;
    const exists = kind === "note" ? this.fake.nodes.some((item) => item.id === id)
      : kind === "source" ? this.fake.sources.some((item) => item.id === id)
        : kind === "thread" ? this.fake.threads.some((item) => item.id === id)
          : kind === "workspace" ? this.fake.workspaces.some((item) => item.id === id)
            : kind === "reflection" && this.fake.learning.reflections.some((item) => item.id === id);
    if (!exists) return failure("That record was not found.", 404);
    if (kind === "note") this.fake.nodes = this.fake.nodes.filter((item) => item.id !== id);
    if (kind === "source") this.fake.sources = this.fake.sources.filter((item) => item.id !== id);
    if (kind === "reflection") this.fake.learning.reflections = this.fake.learning.reflections.filter((item) => item.id !== id);
    if (kind === "thread" || kind === "workspace") {
      const removedThreads = this.fake.threads.filter((item) => kind === "thread" ? item.id === id : item.workspace_id === id).map((item) => item.id);
      this.fake.threads = this.fake.threads.filter((item) => !removedThreads.includes(item.id));
      this.fake.messages = this.fake.messages.filter((item) => !removedThreads.includes(item.thread_id));
      for (const [turnId, turn] of this.fake.turns) if (removedThreads.includes(turn.threadId)) this.fake.turns.delete(turnId);
    }
    if (kind === "workspace") {
      this.fake.workspaces = this.fake.workspaces.filter((item) => item.id !== id);
      this.fake.nodes = this.fake.nodes.filter((item) => item.workspace_id !== id);
      this.fake.sources = this.fake.sources.filter((item) => item.workspace_id !== id);
      this.fake.actions = this.fake.actions.filter((item) => item.workspace_id !== id);
      this.fake.learning.goals = this.fake.learning.goals.filter((item) => item.workspace_id !== id);
    }
    return Response.json({ ok: true });
  }
}
