import type { JobPrep, JobSkill, PlanItem } from "./jobPreps";

const SKILLS: [RegExp, Omit<JobSkill, "must" | "quote" | "evidence">][] = [
  [/\bjava\b/i, { key: "java", label: "Core Java", kind: "java_spring" }],
  [/spring/i, { key: "spring", label: "Spring Boot", kind: "java_spring" }],
  [/kafka/i, { key: "messaging", label: "Kafka and messaging", kind: "hld" }],
  [/system design|distributed/i, { key: "system_design", label: "System design", kind: "hld" }],
  [/algorithm|data structure/i, { key: "dsa", label: "Data structures and algorithms", kind: "dsa" }],
  [/docker|kubernetes/i, { key: "containers", label: "Docker and Kubernetes", kind: "other" }],
];

/** Job prep for previews and tests: skills by keyword, "Java" counted as practised. */
export class FakeJobPreps {
  preps: JobPrep[] = [];
  /** Requests answered before a new prep's map is ready. */
  analyseAfter = 1;
  private reads = new Map<string, number>();
  adopted: string[] = [];

  route(method: string, path: string, body: Record<string, unknown> | null | undefined): Response | null {
    if (path === "/job-preps" && method === "GET") return Response.json({ items: this.preps.map(({ description: _d, skills: _s, plan: _p, later: _l, ...summary }) => summary) });
    if (path === "/job-preps" && method === "POST") {
      const description = String(body?.description ?? "");
      if (description.length < 200) return Response.json({ code: "invalid", message: "Paste the whole posting: 200 to 20,000 characters." }, { status: 422 });
      const prep: JobPrep = {
        id: `jp${this.preps.length + 1}`, workspace_id: String(body?.workspace_id), title: String(body?.title), company: (body?.company as string | null) ?? null,
        weeks: Number(body?.weeks ?? 2), state: "analysing", found_by: null, role: null, goal_id: null, problem: null, created_at: new Date().toISOString(),
        gaps: { none: 0, some: 0, strong: 0 }, description, skills: [], plan: [], later: [],
      };
      this.preps.unshift(prep); this.reads.set(prep.id, 0);
      return Response.json(prep, { status: 202 });
    }
    const one = path.match(/^\/job-preps\/([^/]+)(\/adopt)?$/);
    if (!one) return null;
    const prep = this.preps.find((p) => p.id === one[1]);
    if (!prep) return Response.json({ code: "not_found", message: "That job prep was not found." }, { status: 404 });
    if (method === "DELETE") { this.preps = this.preps.filter((p) => p !== prep); return new Response(null, { status: 204 }); }
    if (one[2] && method === "POST") {
      if (prep.goal_id) return Response.json({ code: "conflict", message: "This plan is already in your goals." }, { status: 409 });
      prep.goal_id = `goal-${prep.id}`; this.adopted.push(prep.id);
      return Response.json(prep);
    }
    if (method === "GET") {
      const reads = (this.reads.get(prep.id) ?? 0) + 1;
      this.reads.set(prep.id, reads);
      if (prep.state === "analysing" && reads >= this.analyseAfter) this.analyse(prep);
      return Response.json(prep);
    }
    return null;
  }

  analyse(prep: JobPrep) {
    const skills: JobSkill[] = SKILLS.filter(([pattern]) => pattern.test(prep.description)).map(([, skill]) => {
      const level = skill.key === "java" ? "strong" : skill.key === "spring" ? "some" : "none";
      return { ...skill, must: skill.key !== "containers", quote: skill.label, evidence: { level, reading: level === "none" ? 0 : 3, answers: level === "strong" ? 6 : 0, recall: 0, interview: null, why: level === "none" ? "Nothing on this in your records yet." : level === "strong" ? "6 answers practised." : "3 passages in your notes and sources." } };
    });
    const plan: PlanItem[] = [];
    skills.filter((s) => s.evidence.level !== "strong").forEach((s, i) => plan.push({ week: Math.min(prep.weeks, 1 + Math.floor(i / 2)), kind: s.evidence.level === "none" ? "learn" : "practice", title: s.evidence.level === "none" ? `Learn ${s.label}, then answer 2 questions on it aloud` : `Answer 3 interview questions on ${s.label} aloud`, minutes: 40, skill: s.key, how: "A study thread.", finish: "Explained in two minutes" }));
    for (let week = 1; week <= prep.weeks; week++) plan.push({ week, kind: "mock", title: `Mock interview: Java and Spring Boot${week === prep.weeks ? " (full length)" : ""}`, minutes: 30, skill: null, how: "Interview page, live voice on.", finish: "Finished", interview_kind: "java_spring" });
    plan.sort((a, b) => a.week - b.week);
    Object.assign(prep, { state: "ready", found_by: "list", skills, plan, gaps: { none: skills.filter((s) => s.evidence.level === "none").length, some: skills.filter((s) => s.evidence.level === "some").length, strong: skills.filter((s) => s.evidence.level === "strong").length } });
  }
}
