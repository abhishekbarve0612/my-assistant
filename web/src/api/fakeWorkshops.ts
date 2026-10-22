/**
 * The fake API's V3 Phase E routes: workshops. Like the server, hints come one at a time and
 * count, the reference stays hidden until the step is done or he asks, and when every check
 * is met the next step opens. Nothing runs the submission.
 */

import type { CheckResult, Workshop, WorkshopStep, WorkshopSubmission } from "./contracts";
import type { FakeServer } from "./fake";

type Body = Record<string, unknown> | null;

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string) =>
  json({ code, message, retryable: false, details: {} }, status);

const LEVELS = ["Nudge", "Pointer", "Worked step"];

interface PlannedStep { title: string; task: string; checks: string[]; hints: string[]; reference: string }
interface FakeStep extends WorkshopStep { allHints: string[]; hiddenReference: string }
interface FakeWorkshop extends Omit<Workshop, "steps"> { steps: FakeStep[] }

export class FakeWorkshops {
  workshops: FakeWorkshop[] = [];
  /** The next plan the assistant writes; without it, there's no model. */
  nextPlan: PlannedStep[] | null = null;
  /** The next review of a submission; without it, no model reviews it and he ticks the checks. */
  nextReview: { summary: string; results: { result: CheckResult; quote: string; message: string }[] } | null = null;

  constructor(private readonly fake: FakeServer) {}

  route(method: string, path: string, _query: URLSearchParams, body: Body): Response | null {
    let match: RegExpMatchArray | null;
    const m = (re: RegExp) => path.match(re);

    if ((match = m(/^\/workspaces\/([^/]+)\/workshops$/))) {
      if (method === "GET") return json({ items: this.workshops.filter((w) => w.workspace_id === match![1] && w.state !== "archived").map(view) });
      const title = String(body?.title ?? "").trim();
      if (!title) return error(422, "invalid", "The project needs 1 to 200 characters.");
      const own = body?.steps as { title: string; task: string; checks: string[] }[] | undefined;
      const workshop: FakeWorkshop = {
        id: this.fake.nextId("ws"), workspace_id: match[1], title, brief: String(body?.brief ?? ""), state: own ? "active" : "preparing",
        origin: own ? "owner" : "model", problem: null, created_at: this.fake.now(), finished_at: null, steps: [],
      };
      this.workshops.unshift(workshop);
      if (own) this.addSteps(workshop, own.map((s) => ({ ...s, hints: [], reference: "" })));
      else this.plan(workshop);
      return json(view(workshop), 201);
    }
    if ((match = m(/^\/workshops\/([^/]+)(?:\/(retry|archive))?$/))) {
      const workshop = this.workshops.find((w) => w.id === match![1]);
      if (!workshop) return error(404, "not_found", "That workshop was not found.");
      if (match[2] === "retry") {
        if (!["no_model", "rejected"].includes(workshop.state)) return error(409, "conflict", "There is nothing to try again on this workshop.");
        this.plan(workshop);
      } else if (match[2] === "archive") workshop.state = "archived";
      return json(view(workshop));
    }
    if ((match = m(/^\/workshop-steps\/([^/]+)\/(hint|reference|submissions)$/))) {
      const found = this.findStep(match[1]);
      if (!found) return error(404, "not_found", "That workshop step was not found.");
      const [workshop, step] = found;
      if (match[2] === "hint") {
        if (step.state !== "current") return error(409, "conflict", "Hints are for the step you're on.");
        if (step.hints_used >= step.allHints.length) return error(409, "conflict", "There are no more hints for this step.");
        step.hints_used += 1;
      } else if (match[2] === "reference") {
        if (!step.hiddenReference) return error(409, "conflict", "This step has no reference.");
        step.reference_asked = true;
      } else {
        if (step.state !== "current") return error(409, "conflict", "Submit work for the step you're on.");
        if (step.submissions.some((s) => s.state === "queued")) return error(409, "conflict", "The last submission is still being reviewed.");
        const content = String(body?.content ?? "").trim();
        if (!content) return error(422, "invalid", "The submission needs 1 to 50000 characters.");
        const submission: WorkshopSubmission = {
          id: this.fake.nextId("sub"), kind: (body?.kind as WorkshopSubmission["kind"]) ?? "paste", filename: (body?.filename as string | null) ?? null,
          content, hints_used: step.hints_used, attempt_id: this.fake.nextId("at"), state: "queued", results: [], summary: null, problem: null,
          created_at: this.fake.now(),
        };
        step.submissions.push(submission);
        this.review(workshop, step, submission);
        return json(view(workshop), 201);
      }
      return json(view(workshop));
    }
    if ((match = m(/^\/workshop-submissions\/([^/]+)\/(retry|self-check)$/))) {
      const found = this.findSubmission(match[1]);
      if (!found) return error(404, "not_found", "That submission was not found.");
      const [workshop, step, submission] = found;
      if (!["no_model", "rejected"].includes(submission.state)) return error(409, "conflict", "This submission is not waiting for that.");
      if (match[2] === "retry") this.review(workshop, step, submission);
      else {
        const met = (body?.met as boolean[] | undefined) ?? [];
        if (met.length !== step.checks.length) return error(422, "invalid", "Say for each check whether it's met.");
        this.reviewed(workshop, step, submission, "self_checked", met.map((ok) => ({ result: ok ? "met" : "not_met", quote: "", message: "" })), null);
      }
      return json(view(workshop));
    }
    return null;
  }

  private plan(workshop: FakeWorkshop) {
    if (!this.nextPlan) { Object.assign(workshop, { state: "no_model", problem: null }); return; }
    Object.assign(workshop, { state: "active", problem: null });
    this.addSteps(workshop, this.nextPlan);
  }

  private addSteps(workshop: FakeWorkshop, steps: PlannedStep[]) {
    workshop.steps = steps.map((s, i) => ({
      id: this.fake.nextId("step"), ordinal: i + 1, title: s.title, task: s.task, checks: s.checks, state: i === 0 ? "current" : "locked",
      hints_total: s.hints.length, hints_used: 0, hints: [], has_reference: Boolean(s.reference), reference: null, reference_asked: false,
      done_at: null, submissions: [], allHints: s.hints, hiddenReference: s.reference,
    }));
  }

  private review(workshop: FakeWorkshop, step: FakeStep, submission: WorkshopSubmission) {
    const next = this.nextReview;
    if (!next) { submission.state = "no_model"; return; }
    this.reviewed(workshop, step, submission, "reviewed", next.results, next.summary);
  }

  private reviewed(workshop: FakeWorkshop, step: FakeStep, submission: WorkshopSubmission, state: WorkshopSubmission["state"],
    results: { result: CheckResult; quote: string; message: string }[], summary: string | null) {
    Object.assign(submission, { state, summary, results: results.map((r, index) => ({ index, ...r })) });
    if (!results.every((r) => r.result === "met")) return;
    step.state = "done";
    step.done_at = this.fake.now();
    const following = workshop.steps.find((s) => s.ordinal === step.ordinal + 1);
    if (following) following.state = "current";
    else Object.assign(workshop, { state: "finished", finished_at: this.fake.now() });
  }

  private findStep(id: string): [FakeWorkshop, FakeStep] | null {
    for (const workshop of this.workshops) {
      const step = workshop.steps.find((s) => s.id === id);
      if (step) return [workshop, step];
    }
    return null;
  }

  private findSubmission(id: string): [FakeWorkshop, FakeStep, WorkshopSubmission] | null {
    for (const workshop of this.workshops) {
      for (const step of workshop.steps) {
        const submission = step.submissions.find((s) => s.id === id);
        if (submission) return [workshop, step, submission];
      }
    }
    return null;
  }
}

function view(workshop: FakeWorkshop): Workshop {
  return {
    ...workshop,
    steps: workshop.steps.map(({ allHints, hiddenReference, ...step }) => ({
      ...step,
      hints: allHints.slice(0, step.hints_used).map((text, i) => ({ level: LEVELS[i], text })),
      reference: hiddenReference && (step.state === "done" || step.reference_asked) ? hiddenReference : null,
      reference_asked: step.reference_asked && step.state !== "done",
    })),
  };
}
