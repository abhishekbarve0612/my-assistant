import type { FakeServer } from "./fake";
import type { Debrief, DebriefFeedbackKind, DebriefSettingsData, EvidenceEntry } from "./debrief";
const json = (body: unknown, status = 200) => Response.json(body, { status });
const error = (message: string, status = 404, code = "not_found") => json({ code, message }, status);
export class FakeDebrief {
  items: Debrief[] = [];
  evidence: EvidenceEntry[] = [];
  settings: DebriefSettingsData = { enabled: true, write_after: "04:00", tone: "direct", max_tasks: 3, telegram: true };
  constructor(private readonly fake: FakeServer) {}
  add(overrides: Partial<Debrief> = {}): Debrief {
    const today = this.fake.now().slice(0, 10);
    const yesterday = new Date(Date.parse(`${today}T12:00:00Z`) - 86400000).toISOString().slice(0, 10);
    const d: Debrief = { id: this.fake.nextId("debrief"), local_date: today, covers_date: yesterday, revision: this.items.length + 1, origin: "schedule", state: "ready", wording: "template", tone: this.settings.tone, counts: { items: 2, records: 3, sources: ["dsa"] }, went_well: [], noticed: [], better: null, tasks: [], note: null, reason: "Demo wording", created_at: this.fake.now(), updated_at: this.fake.now(), ...overrides };
    this.items.push(d); return d;
  }
  route(method: string, path: string, body: Record<string, unknown> | null, query = new URLSearchParams()): Response {
    if (path === "/evidence") return json({ items: this.evidence });
    if (path.startsWith("/evidence/")) {
      const [, , kind, id] = path.split("/").map(decodeURIComponent);
      const entry = this.evidence.find(e => e.ref.kind === kind && e.ref.id === id);
      return entry ? json(entry) : error("The cited evidence is not available.");
    }
    if (path === "/debriefs/settings") {
      if (method === "PUT") this.settings = { ...this.settings, ...body } as DebriefSettingsData;
      return json(this.settings);
    }
    if (path === "/debriefs/today") return json({ debrief: this.items.filter((d) => ["ready", "writing"].includes(d.state)).at(-1) ?? null });
    if (path === "/debriefs" && method === "GET") {
      const all = this.items.filter(d => ["ready", "dismissed"].includes(d.state)).slice().sort((a,b) => b.local_date.localeCompare(a.local_date) || b.revision - a.revision).map((d) => ({ id: d.id, local_date: d.local_date, covers_date: d.covers_date, origin: d.origin, state: d.state, went_well: d.went_well.length, noticed: d.noticed.length, tasks: d.tasks.length, first_line: d.went_well[0]?.text ?? d.noticed[0]?.text ?? "" }));
      const before = query.get("before"); const index = before ? all.findIndex(d => d.id === before) : -1;
      if (before && index === -1) return error("That history position is not available.");
      const limit = Math.max(1,Math.min(100,Number(query.get("limit") ?? 30))); const start = index + 1;
      const items = all.slice(start,start+limit);
      return json({items,next_before: start + limit < all.length ? items.at(-1)?.id ?? null : null});
    }
    if (path === "/debriefs/run" && method === "POST") {
      if (this.items.filter((d) => d.origin === "owner" && d.local_date === this.fake.now().slice(0, 10)).length >= 2) return error("You've looked over today twice already.", 429, "too_many_attempts");
      return json(this.add({ origin: "owner", covers_date: this.fake.now().slice(0, 10), tasks: [], state: "writing" }), 202);
    }
    const [, , id, action] = path.split("/").map(decodeURIComponent);
    const d = this.items.find((d) => d.id === id);
    if (!d) return error("That debrief was not found.");
    if (method === "GET") return json(d);
    if (action === "dismiss") { if (d.state === "ready") d.state = "dismissed"; return json(d); }
    if (action === "feedback") {
      const kind = body?.kind as DebriefFeedbackKind; const target = String(body?.target ?? "");
      if (kind === "not_right") {
        const refs = d.went_well.find((w) => w.id === target)?.ref;
        const many = d.noticed.find((n) => n.key === target)?.refs ?? (d.better?.key === target ? d.better.refs : []);
        const held = refs ? [refs] : many;
        this.evidence = this.evidence.filter((e) => !held.some((ref) => ref.kind === e.ref.kind && ref.id === e.ref.id));
        d.went_well = d.went_well.filter((w) => w.id !== target); d.noticed = d.noticed.filter((n) => n.key !== target);
        if (d.better?.key === target) d.better = null;
      } else if (kind === "not_now") {
        const task = d.tasks.find((t) => t.key === target); if (!task) return error("That task isn't on this debrief.");
        task.state = "not_now";
        const a = this.fake.actions.find((a) => a.id === task.action_id); if (a?.state === "suggested") a.state = "dropped";
      } else if (kind === "too_much") this.settings.max_tasks = Math.max(1, this.settings.max_tasks - 1);
      else if (kind === "too_soft" || kind === "too_harsh") {
        const tones = ["gentle", "direct", "blunt"] as const;
        this.settings.tone = tones[Math.max(0, Math.min(2, tones.indexOf(this.settings.tone) + (kind === "too_soft" ? 1 : -1)))];
      }
      d.updated_at = this.fake.now(); return json(d);
    }
    return error("That route wasn't found.");
  }
}
