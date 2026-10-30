import recorded from "./__fixtures__/companion-contract.json";
import type { FakeServer } from "./fake";
import type { Mission, MissionAction } from "./learningMissions";

export class FakeLearningMissions {
  runs: Mission[] = []; private positions = new Map<string, number>();
  constructor(private readonly fake: FakeServer) {}
  route(method: string, path: string, body: Record<string, unknown> | null): Response | undefined {
    if (!path.startsWith("/learning/missions")) return;
    const fail = (message: string, status = 422) => Response.json({ code: status === 409 ? "stale_revision" : "invalid", message }, { status });
    if (!this.fake.teachingBoards.enabled) return fail("Missions are disabled.", 404);
    if (path === "/learning/missions/catalog") return Response.json(recorded.mission_catalog);
    if (path === "/learning/missions") {
      const frames = recorded.missions[body?.catalog_id as keyof typeof recorded.missions];
      if (!frames) return fail("Choose an authored mission.");
      return this.fake.once(body, "mission.start", body, 201, () => { const run = { ...structuredClone(frames[0]), id: this.fake.nextId("mission"), workspace_id: String(body!.workspace_id), thread_id: String(body!.thread_id) } as Mission; this.runs.push(run); this.positions.set(run.id, 0); return structuredClone(run); });
    }
    const run = this.runs.find(r => r.id === decodeURIComponent(path.split("/")[3]));
    if (!run) return fail("That mission isn't available.", 404);
    if (method === "GET") { if (run.checkpoint?.kind === "activity") run.checkpoint.activity = this.fake.learningActivities.runs.find(a => a.id === (run.checkpoint?.kind === "activity" ? run.checkpoint.activity.id : "")) ?? run.checkpoint.activity; return Response.json(run); }
    const replay = this.fake.replay(body, body, "mission.act"); if (replay) return replay;
    if (body!.expected_revision !== run.revision) return fail("This mission changed. Reload it.", 409);
    const action = body!.action as MissionAction;
    if (action.type === "choose" && run.checkpoint?.kind === "choice" && action.choice_id !== run.checkpoint.choices[0]?.id && action.choice_id !== "review") return fail("This preview has one recorded path. Use the real server to explore every branch.");
    return this.fake.once(body, "mission.act", body, 200, () => {
      if (["pause", "resume", "end"].includes(action.type)) run.state = action.type === "pause" ? "paused" : action.type === "resume" ? "active" : "ended";
      else {
        const position = this.positions.get(run.id) ?? 0; const nextPosition = position === 0 ? 1 : position === 1 ? 3 : 4;
        const frames = recorded.missions[run.catalog_id as keyof typeof recorded.missions]; const next = structuredClone(frames[nextPosition]) as Mission;
        const revision = run.revision; Object.assign(run, next, { id: run.id, workspace_id: run.workspace_id, thread_id: run.thread_id, revision }); this.positions.set(run.id, nextPosition);
        if (run.checkpoint?.kind === "activity") {
          const review = structuredClone(frames[2].checkpoint) as Mission["checkpoint"];
          run.checkpoint.activity.id = this.fake.nextId("mission-activity"); run.checkpoint.activity.thread_id = run.thread_id; run.checkpoint.activity.workspace_id = run.workspace_id;
          this.fake.learningActivities.runs.push(run.checkpoint.activity);
          if (review?.kind === "activity") this.fake.learningActivities.checkedPreviews.set(run.checkpoint.activity.id, review.activity);
        }
      }
      run.revision++; return structuredClone(run);
    });
  }
}
