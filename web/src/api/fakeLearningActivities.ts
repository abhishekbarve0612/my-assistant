import recorded from "./__fixtures__/companion-contract.json";
import type { FakeServer } from "./fake";
import type { Activity, ActivityCommand, CatalogItem, LearningState, OverlayList, StuckEpisode } from "./learningActivities";

const json = (data: unknown, status = 200) => Response.json(data, { status });
const error = (message: string, code = "invalid", status = 422) => json({ code, message }, status);
/** Preview responses start with recorded backend contracts. No generated grades or provider calls. */
export class FakeLearningActivities {
  enabled = import.meta.env.VITE_COMPANION_PREVIEW === "1";
  runs: Activity[] = []; episodes: StuckEpisode[] = [];
  checkedPreviews = new Map<string, Activity>();
  constructor(private readonly fake: FakeServer) {}
  route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Response | undefined {
    if (path === "/learning/companion-capabilities") return json({ learning: this.enabled, visual: this.fake.teachingBoards.enabled, personal: this.fake.personalCoaching.enabled });
    const relevant = path.startsWith("/learning/activit") || path.startsWith("/learning/stuck") || /^\/threads\/[^/]+\/learning-state$/.test(path) || /^\/notes\/[^/]+\/(learning-overlays|skim)(\/reveal)?$/.test(path) || path.startsWith("/note-learning-overlays/") || /^\/map-nodes\/[^/]+\/assistance$/.test(path);
    if (!relevant) return undefined;
    if (!this.enabled) return error("This companion capability is not enabled.", "not_found", 404);
    if (path === "/learning/activity-catalog") return json(recorded.catalog);
    if (path.endsWith("/learning-state")) {
      const thread = decodeURIComponent(path.split("/")[2]);
      const result: LearningState = { activity: [...this.runs].reverse().find(r => r.thread_id === thread) ?? null, stuck: [...this.episodes].reverse().find(r => (r as StuckEpisode & { thread_id: string }).thread_id === thread) ?? null, learn: null, board: [...this.fake.teachingBoards.boards].reverse().find(b => b.thread_id === thread) ?? null, mission: [...this.fake.learningMissions.runs].reverse().find(m => m.thread_id === thread) ?? null };
      return json(result);
    }
    if (path.endsWith("/assistance")) return json(recorded.assistance);
    if (path === "/learning/activities" && method === "POST") {
      const starter = (recorded.catalog.items as CatalogItem[]).find(i => i.id === body?.fixture_id);
      if (!starter) return error("This preview offers authored starters. Use the real server for practice about your current topic.");
      return this.fake.once(body, "activity.create", body, 201, () => {
        const sample = recorded.runs[starter.id as keyof typeof recorded.runs];
        const run = { ...structuredClone(sample), id: this.fake.nextId("activity"), workspace_id: String(body!.workspace_id), thread_id: String(body!.thread_id), topic_id: body!.topic_id ? String(body!.topic_id) : null } as Activity;
        this.runs.push(run); return structuredClone(run);
      });
    }
    const activityMatch = path.match(/^\/learning\/activities\/([^/]+)(\/actions)?$/);
    if (activityMatch) {
      const run = this.runs.find(r => r.id === activityMatch[1]);
      if (!run) return error("That activity isn't available.", "not_found", 404);
      if (method === "GET") return json(run);
      return this.fake.once(body, "activity.act", body, 200, () => {
        if (run.revision !== body!.expected_revision) throw { code: "stale_revision", message: "Reload this activity." };
        const action = body!.action as ActivityCommand["action"];
        if (action.type === "hint") { run.hints = [...recorded.hinted.hints]; run.hints_remaining = 0; }
        if (action.type === "reveal") run.revealed_answer = run.kind === "choose" && run.prompt === recorded.runs["queue-order"].prompt ? "fifo" : "Preview: open the real server for this activity's reference answer.";
        if (action.type === "pause") run.state = "paused";
        if (action.type === "resume") run.state = "active";
        if (action.type === "submit") { run.state = "submitted"; run.attempt_id = this.fake.nextId("attempt"); run.feedback = null; run.review_status = "self_review";
          const checked = this.checkedPreviews.get(run.id);
          if (checked?.feedback) { run.feedback = { ...structuredClone(checked.feedback), outcome: action.value === checked.revealed_answer ? "right" : "wrong", text: action.value === checked.revealed_answer ? checked.feedback.text : "This choice does not match the authored check. Compare it with the reference answer." }; run.revealed_answer = checked.revealed_answer; delete run.review_status; }
        }
        run.revision++; return structuredClone(run);
      });
    }
    if (path === "/learning/stuck" && method === "POST") return this.fake.once(body, "stuck.start", body, 201, () => {
      const episode = { ...structuredClone(recorded.stuck), id: this.fake.nextId("stuck"), message: String(body!.message), reason: String(body!.reason ?? "unknown"), thread_id: String(body!.thread_id) } as StuckEpisode;
      this.episodes.push(episode); return structuredClone(episode);
    });
    const episodeMatch = path.match(/^\/learning\/stuck\/([^/]+)(?:\/(intervention|outcome))?$/);
    if (episodeMatch) {
      const episode = this.episodes.find(e => e.id === episodeMatch[1]);
      if (!episode) return error("That help session isn't available.", "not_found", 404);
      if (method === "GET") return json(episode);
      return this.fake.once(body, "stuck.change", body, 200, () => {
        if (episode.revision !== body!.expected_revision) throw { code: "stale_revision", message: "Reload this help session." };
        if (episodeMatch[2] === "intervention") { episode.intervention = String(body!.intervention); episode.prompt = episode.intervention === "pause" ? "Your stopping point is saved." : recorded.intervention.prompt; if (episode.intervention === "pause") episode.state = "paused"; }
        else { episode.intervention = null; episode.state = body!.outcome === "not_yet" ? "active" : body!.outcome === "paused" ? "paused" : "ended"; }
        episode.revision++; return structuredClone(episode);
      });
    }
    const note = path.match(/^\/notes\/([^/]+)\/(learning-overlays|skim)(\/reveal)?$/);
    if (note) {
      const revision = query.get("revision_id") ?? String(body?.revision_id ?? "");
      if (method === "POST") return this.fake.once(body, "overlay.reveal", body, 200, () => recorded.skim_answer);
      if (note[2] === "skim") return json({ ...recorded.skim, note_id: note[1], revision_id: revision });
      const data: OverlayList = { ...recorded.overlays, note_id: note[1], revision_id: revision, items: [] };
      return json(data);
    }
    return error("This preview action is available on the real server.");
  }
}
