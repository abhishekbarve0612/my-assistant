/**
 * The fake API's V3 Phase C routes: misconceptions and exercises. Like the server, a
 * misconception resolves after two clean days, exercises rotate formats, and what a correct
 * answer says stays hidden until he answers.
 */

import type { Exercise, ExerciseFormat, ExerciseMark, ExerciseResult, Misconception } from "./contracts";
import type { FakeServer } from "./fake";

type Body = Record<string, unknown> | null;

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string) =>
  json({ code, message, retryable: false, details: {} }, status);

const FORMATS: ExerciseFormat[] = ["explain", "apply", "spot_mistake", "compare"];
const LABELS: Record<ExerciseFormat, string> = {
  explain: "Explain it", apply: "Apply it", spot_mistake: "Spot the mistake", compare: "Compare", teach_back: "Teach it back",
};

interface FakeExercise extends Exercise {
  /** Kept back until answered, as the server does. */
  hiddenExpected: string;
}

export class FakeAdaptive {
  misconceptions: Misconception[] = [];
  exercises: FakeExercise[] = [];
  /** What the next generated exercise holds; tests set it. Without it, there's no model. */
  nextExercise: Pick<Exercise, "prompt" | "hint" | "rubric"> & { expected: string } | null = null;
  /** The next check of an answer; without it, no model checks it and he marks it himself. */
  nextGrade: { result: ExerciseResult; summary: string; marks: ExerciseMark[] } | null = null;
  /** The local date answers count on; tests move it. */
  today = "2026-10-22";

  constructor(private readonly fake: FakeServer) {}

  addMisconception(workspaceId: string, statement: string, overrides: Partial<Misconception> = {}): Misconception {
    const item: Misconception = {
      id: this.fake.nextId("mc"), workspace_id: workspaceId, statement, topic: "", state: "open", origin: "owner", evidence: [],
      progress: { fixed_days: 0, needed_days: 2, last_result: null }, created_at: this.fake.now(), updated_at: this.fake.now(),
      opened_at: this.fake.now(), resolved_at: null, ...overrides,
    };
    this.misconceptions.unshift(item);
    return item;
  }

  route(method: string, path: string, query: URLSearchParams, body: Body): Response | null {
    let match: RegExpMatchArray | null;
    const m = (re: RegExp) => path.match(re);

    if ((match = m(/^\/workspaces\/([^/]+)\/misconceptions$/))) {
      if (method === "GET") return json({ items: this.misconceptions.filter((i) => i.workspace_id === match![1]) });
      return json(this.addMisconception(match[1], String(body?.statement ?? ""), { topic: String(body?.topic ?? "") }), 201);
    }
    if ((match = m(/^\/misconceptions\/([^/]+)(?:\/(decide|merge|exercises))?$/))) {
      const item = this.misconceptions.find((i) => i.id === match![1]);
      if (!item) return error(404, "not_found", "That misconception was not found.");
      if (method === "PATCH") { item.statement = String(body?.statement ?? item.statement); return json(item); }
      if (match[2] === "decide") {
        const action = String(body?.action);
        item.state = action === "accept" || action === "reopen" ? "open" : action === "dismiss" ? "dismissed" : "resolved";
        if (item.state === "resolved") item.resolved_at = this.fake.now();
        return json(item);
      }
      if (match[2] === "merge") {
        const other = this.misconceptions.find((i) => i.id === body?.other_id);
        if (!other) return error(404, "not_found", "That misconception was not found.");
        item.evidence.push(...other.evidence);
        this.exercises.filter((e) => e.target.id === other.id).forEach((e) => { e.target.id = item.id; });
        this.misconceptions = this.misconceptions.filter((i) => i !== other);
        return json(item);
      }
      if (match[2] === "exercises") {
        if (!["open", "repairing"].includes(item.state)) return error(409, "conflict", "Only an open misconception gets exercises.");
        if (item.state === "open") item.state = "repairing";
        return json(this.make(item.workspace_id, { kind: "misconception", id: item.id, label: item.statement }, Boolean(body?.teach_back)), 201);
      }
      return json(item);
    }
    if ((match = m(/^\/recall-items\/([^/]+)\/exercises$/))) {
      const item = this.fake.learning.recall.find((r) => r.id === match![1]);
      if (!item) return error(404, "not_found", "That recall item was not found.");
      return json(this.make(item.workspace_id, { kind: "recall_item", id: item.id, label: item.question }, false), 201);
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/exercises$/))) {
      const forTarget = query.get("misconception_id") ?? query.get("recall_item_id");
      return json({ items: this.exercises.filter((e) => e.workspace_id === match![1] && e.state !== "retired" && (!forTarget || e.target.id === forTarget)).map(view) });
    }
    if ((match = m(/^\/exercises\/([^/]+)(?:\/(answer|self-grade|retry|retire))?$/))) {
      const exercise = this.exercises.find((e) => e.id === match![1]);
      if (!exercise) return error(404, "not_found", "That exercise was not found.");
      if (match[2] === "answer") {
        if (exercise.state !== "ready") return error(409, "conflict", "This exercise can't take an answer now.");
        Object.assign(exercise, { state: "answered", answer: String(body?.answer ?? ""), hints_used: Number(body?.hints_used ?? 0), answered_on: this.today, attempt_id: this.fake.nextId("at") });
        this.grade(exercise);
      } else if (match[2] === "self-grade") {
        if (exercise.state !== "answered") return error(409, "conflict", "This exercise is not waiting for a mark.");
        this.graded(exercise, body?.result as ExerciseResult, "owner", null, []);
      } else if (match[2] === "retry") {
        if (exercise.state === "no_model" || exercise.state === "rejected") this.fill(exercise);
        else this.grade(exercise);
      } else if (match[2] === "retire") exercise.state = "retired";
      return json(view(exercise));
    }
    return null;
  }

  private make(workspaceId: string, target: Exercise["target"], teachBack: boolean): Exercise {
    const previous = this.exercises.find((e) => e.target.id === target.id && e.format !== "teach_back");
    const format: ExerciseFormat = teachBack ? "teach_back"
      : previous ? FORMATS[(FORMATS.indexOf(previous.format) + 1) % FORMATS.length]
      : target.kind === "misconception" ? "apply" : "explain";
    const exercise: FakeExercise = {
      id: this.fake.nextId("ex"), workspace_id: workspaceId, target, format, format_label: LABELS[format], state: "preparing",
      prompt: "", hint: "", expected: null, hiddenExpected: "", rubric: [], source_ref: null, problem: null, answer: null, hints_used: 0,
      answered_on: null, attempt_id: null, grade_state: null, grade_problem: null, result: null, result_origin: null, summary: null,
      marks: [], created_at: this.fake.now(), updated_at: this.fake.now(),
    };
    this.exercises.unshift(exercise);
    if (teachBack) {
      Object.assign(exercise, {
        state: "ready",
        prompt: `Explain in your own words what is actually true here: ${target.label}. Say why the mistaken idea goes wrong, and give a small example.`,
        rubric: ["States what is actually true, in their own words", "Explains why the mistaken idea goes wrong", "Gives a small example"],
      });
    } else this.fill(exercise);
    return view(exercise);
  }

  private fill(exercise: FakeExercise) {
    const next = this.nextExercise;
    if (!next) { Object.assign(exercise, { state: "no_model", problem: null }); return; }
    Object.assign(exercise, { state: "ready", prompt: next.prompt, hint: next.hint, rubric: next.rubric, hiddenExpected: next.expected, problem: null });
  }

  private grade(exercise: FakeExercise) {
    const next = this.nextGrade;
    if (!next) { exercise.grade_state = "no_model"; return; }
    this.graded(exercise, next.result, "model", next.summary, next.marks);
  }

  private graded(exercise: FakeExercise, result: ExerciseResult, origin: "model" | "owner", summary: string | null, marks: ExerciseMark[]) {
    Object.assign(exercise, { state: "graded", result, result_origin: origin, summary, marks, grade_state: origin === "model" ? "ready" : exercise.grade_state });
    const item = this.misconceptions.find((i) => i.id === exercise.target.id);
    if (!item || !["open", "repairing"].includes(item.state)) return;
    const days = new Set<string>();
    for (const e of [...this.exercises].reverse().filter((x) => x.target.id === item.id && x.state === "graded")) {
      if (e.result === "wrong") days.clear();
      else if (e.result === "correct" && e.hints_used === 0 && e.answered_on) days.add(e.answered_on);
    }
    item.progress = { fixed_days: days.size, needed_days: 2, last_result: result };
    item.state = result === "wrong" ? "open" : days.size >= 2 ? "resolved" : "repairing";
    if (item.state === "resolved") item.resolved_at = this.fake.now();
  }
}

function view(exercise: FakeExercise): Exercise {
  const { hiddenExpected, ...rest } = exercise;
  const answered = exercise.state === "answered" || exercise.state === "graded";
  return { ...rest, expected: answered ? hiddenExpected : null };
}
