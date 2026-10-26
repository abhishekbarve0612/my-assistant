/**
 * The fake API's interview routes (V2 Phase B): the question bank and its imports, timed
 * sessions on a clock the fake owns, feedback, and readiness. Like the real server, a session's
 * time comes from the server clock, so a reload shows the time that is really left.
 */

import type {
  ImportReport,
  InterviewDelivery,
  InterviewFeedback,
  InterviewKind,
  InterviewQuestion,
  InterviewReview,
  InterviewSession,
  Job,
  QuestionKind,
  Readiness,
} from "./contracts";
import type { FakeServer } from "./fake";
import { KIND_TITLES } from "../features/interview/kinds";

type Body = Record<string, unknown> | null;

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string, details: Record<string, unknown> = {}) =>
  json({ code, message, retryable: false, details }, status);

const TIMEBOX: Record<InterviewKind, number> = { dsa: 45, lld: 45, hld: 45, java_spring: 20, hr: 30, screening: 20 };
const COUNT: Record<InterviewKind, number> = { dsa: 2, lld: 1, hld: 1, java_spring: 4, hr: 4, screening: 5 };

interface FakeSession extends Omit<InterviewSession, "remaining_seconds" | "question" | "question_number" | "question_count" | "hints_used"> {
  question_ids: string[];
  current_index: number;
  /** Seconds left when paused; while running, the deadline decides. */
  left: number;
}

export class FakeInterview {
  questions: InterviewQuestion[] = [];
  sessions: FakeSession[] = [];
  feedback = new Map<string, InterviewFeedback>();
  /** What the next import finds; tests set it. */
  nextImport: Omit<ImportReport, "items"> & { texts: { text: string; outcome: "new" | "version" | "duplicate"; kind?: QuestionKind }[] } | null = null;
  /** The reviews an ended session gets; tests set it. Without it, reviews wait as queued. */
  nextFeedback: Omit<InterviewReview, "id" | "question_id" | "question_text">[] | null = null;
  /** Delivery notes the next ended interview reports, as if its answers were spoken. */
  nextDelivery: InterviewDelivery | null = null;
  readiness: Readiness = { items: [], suggestions: [], note: "These are practice scores from your own sessions, with disputed ones left out. They describe how your answers went, not how a real interview would go." };
  /** The server clock, in milliseconds. */
  clock = Date.UTC(2026, 9, 22, 4, 30);

  constructor(private readonly fake: FakeServer) {}

  advance(seconds: number) {
    this.clock += seconds * 1000;
  }

  addQuestion(text: string, kind: QuestionKind = "dsa", overrides: Partial<InterviewQuestion> = {}): InterviewQuestion {
    const question: InterviewQuestion = {
      id: this.fake.nextId("q"), kind, topic: "General", level: "basic", state: "approved", version: 1, text,
      rubric_notes: "", reference_notes: "", origin: "owner", pending_version: null, sources: [],
      created_at: this.fake.now(), updated_at: this.fake.now(), ...overrides,
    };
    this.questions.push(question);
    return question;
  }

  /** Refuses a message to an interview thread that isn't running, as the server does. */
  beforeTurn(threadId: string): Response | null {
    const session = this.sessions.find((s) => s.thread_id === threadId);
    if (!session) return null;
    this.expire(session);
    if (session.state === "paused") return error(409, "conflict", "The interview is paused. Resume it to carry on.");
    if (session.state !== "running" && this.fake.threads.find((t) => t.id === threadId)?.role === "interviewer") {
      return error(409, "session_ended", session.end_reason === "timebox" ? "Time's up: this interview has ended. Feedback is on its way." : "This interview has ended.", { session_id: session.id });
    }
    return null;
  }

  route(method: string, path: string, query: URLSearchParams, body: Body): Response | null {
    const m = (pattern: RegExp) => path.match(pattern);
    let match: RegExpMatchArray | null;
    const fake = this.fake;
    if (!path.startsWith("/interview/")) return null;

    if (path === "/interview/questions") {
      if (method === "GET") {
        return json({ items: this.questions.filter((q) => (!query.get("state") || q.state === query.get("state")) && (!query.get("kind") || q.kind === query.get("kind"))) });
      }
      const text = String(body?.text ?? "").trim();
      const duplicate = this.questions.find((q) => q.text.toLowerCase() === text.toLowerCase());
      if (duplicate) return error(409, "conflict", "That question is already in your bank.", { question_id: duplicate.id });
      return fake.once(body, "question.add", { text, kind: body?.kind }, 201, () =>
        this.addQuestion(text, body?.kind as QuestionKind, { topic: String(body?.topic ?? ""), level: (body?.level as InterviewQuestion["level"]) ?? "basic", rubric_notes: String(body?.rubric_notes ?? ""), reference_notes: String(body?.reference_notes ?? "") }));
    }
    if (path === "/interview/questions/decide") {
      const decisions = (body?.decisions as { question_id: string; action: string }[]) ?? [];
      return fake.once(body, "question.decide", decisions, 200, () => ({
        questions: decisions.map((d) => {
          const question = this.questions.find((q) => q.id === d.question_id)!;
          if (d.action === "approve") {
            if (question.pending_version) Object.assign(question, { text: question.pending_version.text, version: question.pending_version.version, pending_version: null });
            question.state = question.state === "pending" ? "approved" : question.state;
          }
          if (d.action === "retire") question.state = "retired";
          if (d.action === "reject_version") question.pending_version = null;
          return question;
        }),
      }));
    }
    if ((match = m(/^\/interview\/questions\/([^/]+)$/))) {
      const question = this.questions.find((q) => q.id === match![1]);
      if (!question) return error(404, "not_found", "That question was not found.");
      if (method === "GET") return json(question);
      const { request_id: _r, ...changes } = body ?? {};
      return fake.once(body, `question.update:${question.id}`, changes, 200, () => Object.assign(question, changes, { updated_at: fake.now() }));
    }
    if (path === "/interview/imports") {
      return fake.once(body, "question.import", { source_ids: body?.source_ids, folder_id: body?.folder_id }, 202, () => {
        const found = this.nextImport ?? { new: 0, versions: 0, duplicates: 0, sources: 1, model_problems: [], unreadable: [], no_questions_found: [], texts: [] };
        const { texts, ...counts } = found;
        const items = texts.map((t) => {
          const existing = this.questions.find((q) => q.text === t.text);
          const question = t.outcome === "new" || !existing ? this.addQuestion(t.text, t.kind ?? "dsa", { state: "pending", origin: "import" }) : existing;
          if (t.outcome === "version") question.pending_version = { version: question.version + 1, text: `${t.text} (reworded)` };
          return { question_id: question.id, outcome: t.outcome, text: t.text };
        });
        const job: Job = {
          id: fake.nextId("job"), workspace_id: "", kind: "interview.import", state: "succeeded", attempts: 1,
          result: { ...counts, items } as unknown as Record<string, unknown>, error: null, created_at: fake.now(), updated_at: fake.now(),
        };
        fake.jobs.push(job);
        return { ...job, state: "queued", result: null };
      });
    }

    if (path === "/interview/sessions") {
      if (method === "GET") {
        const workspace = query.get("workspace_id");
        return json({ items: this.sessions.filter((s) => !workspace || s.workspace_id === workspace).slice().reverse().map((s) => this.view(s)) });
      }
      return fake.once(body, "interview.start", { ...body, request_id: undefined }, 201, () => this.start(body));
    }
    if ((match = m(/^\/interview\/sessions\/([^/]+)\/feedback$/))) {
      const session = this.sessions.find((s) => s.id === match![1]);
      if (!session) return error(404, "not_found", "That interview was not found.");
      return json(this.feedback.get(session.id) ?? { session_id: session.id, reviews: [] });
    }
    if ((match = m(/^\/interview\/sessions\/([^/]+)\/feedback\/retry$/))) {
      const current = this.feedback.get(match[1]);
      if (!current) return error(404, "not_found", "That interview was not found.");
      current.reviews = current.reviews.map((r) => (r.state === "rejected" || r.state === "no_model" ? { ...r, state: "queued", problem: null } : r));
      return json(current);
    }
    if ((match = m(/^\/interview\/sessions\/([^/]+)$/))) {
      const session = this.sessions.find((s) => s.id === match![1]);
      if (!session) return error(404, "not_found", "That interview was not found.");
      this.expire(session);
      return json(this.view(session));
    }
    if ((match = m(/^\/interview\/sessions\/([^/]+)\/([a-z]+)$/))) {
      const session = this.sessions.find((s) => s.id === match![1]);
      if (!session) return error(404, "not_found", "That interview was not found.");
      const action = match[2];
      if (!["pause", "resume", "next", "hint", "switch", "end"].includes(action)) return error(404, "not_found", "That interview action does not exist.");
      this.expire(session);
      const replay = fake.replay(body, { session: session.id, action }, `interview.${action}`);
      if (replay) return replay;
      const refused = this.act(session, action);
      if (refused) return refused;
      const result = this.view(session);
      fake.remember(body, { session: session.id, action }, 200, result, `interview.${action}`);
      return json(result);
    }
    if ((match = m(/^\/interview\/scores\/([^/]+)\/dispute$/))) {
      for (const report of this.feedback.values()) {
        for (const review of report.reviews) {
          const score = review.scores.find((s) => s.id === match![1]);
          if (score) return fake.once(body, "score.dispute", { score: score.id, reason: body?.reason }, 200, () => Object.assign(score, { disputed: true }));
        }
      }
      return error(404, "not_found", "That score was not found.");
    }
    if (path === "/interview/readiness") return json(this.readiness);
    if (path === "/interview/suggestions/accept") {
      const suggestion = this.readiness.suggestions.find((s) => s.review_id === body?.review_id);
      if (!suggestion) return error(404, "not_found", "That review was not found.");
      return fake.once(body, "suggestion.accept", { review: suggestion.review_id }, 201, () => {
        const action = {
          id: fake.nextId("a"), workspace_id: suggestion.workspace_id, kind: body?.goal_id ? "commitment" : "todo", goal_id: (body?.goal_id as string) ?? null,
          title: suggestion.title, reason: suggestion.reason, minutes: 30, finish_condition: "Review the material, then answer the question again in practice.",
          smaller_version: "Read the material once.", smaller_minutes: 10, state: "accepted", deferred_until: null, due_at: null, personal: !body?.goal_id,
          refs: suggestion.material.map((m) => ({ kind: m.kind, id: m.source_id })), origin_message_id: null, created_by: "owner", planned_on: null,
          revision: "r1", created_at: fake.now(), updated_at: fake.now(),
        } as const;
        fake.actions.push({ ...action, refs: [...action.refs] });
        return action;
      });
    }
    return null;
  }

  private start(body: Body): InterviewSession | Response {
    const kind = body?.kind as InterviewKind;
    const workspace = String(body?.workspace_id ?? "");
    const chosen = body?.question_ids as string[] | undefined;
    const pool = this.questions.filter((q) => q.kind === kind && (q.state === "approved" || (body?.include_pending && q.state === "pending")));
    const ids = chosen ?? pool.slice(0, COUNT[kind]).map((q) => q.id);
    const minutes = Number(body?.timebox_minutes ?? TIMEBOX[kind]);
    const thread = this.fake.addThread(workspace, `${KIND_TITLES[kind]} interview`, "interviewer");
    const session: FakeSession = {
      id: this.fake.nextId("s"), workspace_id: workspace, thread_id: thread.id, kind, topic: (body?.topic as string) ?? null,
      level: (body?.level as InterviewSession["level"]) ?? "basic", mode: (body?.mode as InterviewSession["mode"]) ?? "interviewer",
      hint_policy: (body?.hint_policy as InterviewSession["hint_policy"]) ?? "on_request", timebox_minutes: minutes, state: "running",
      deadline_at: new Date(this.clock + minutes * 60_000).toISOString(), reviewed_session_id: null, end_reason: null,
      created_at: new Date(this.clock).toISOString(), ended_at: null, question_ids: ids, current_index: 0, left: minutes * 60,
      events: ids.length ? [{ kind: "question", question_id: ids[0], detail: "", at: new Date(this.clock).toISOString() }] : [],
    };
    this.sessions.push(session);
    return this.view(session);
  }

  private act(session: FakeSession, action: string): Response | null {
    const at = new Date(this.clock).toISOString();
    const live = session.state === "running" || session.state === "paused";
    const current = session.question_ids[session.current_index] ?? null;
    const event = (kind: InterviewSession["events"][number]["kind"], detail = "", question_id: string | null = current) => session.events.push({ kind, question_id, detail, at });
    switch (action) {
      case "pause":
        if (session.state !== "running") return error(409, "conflict", "Only a running interview can be paused.");
        session.left = this.left(session);
        Object.assign(session, { state: "paused", deadline_at: null });
        event("pause");
        return null;
      case "resume":
        if (session.state !== "paused") return error(409, "conflict", "Only a paused interview can be resumed.");
        Object.assign(session, { state: "running", deadline_at: new Date(this.clock + session.left * 1000).toISOString() });
        event("resume");
        return null;
      case "hint":
        if (session.state !== "running") return error(409, "conflict", "The interview isn't running.");
        if (session.hint_policy === "none") return error(409, "conflict", "Hints are off for this interview.");
        event("hint");
        return null;
      case "next":
        if (session.state !== "running") return error(409, "conflict", "The interview isn't running.");
        if (session.current_index + 1 >= session.question_ids.length) { this.end(session, "questions_done"); return null; }
        session.current_index += 1;
        event("question", "", session.question_ids[session.current_index]);
        return null;
      case "switch":
        if (!live) return error(409, "conflict", "This interview has already finished.");
        Object.assign(session, { state: "switched_to_tutoring", deadline_at: null, ended_at: at });
        event("switch");
        this.fake.threads.find((t) => t.id === session.thread_id)!.role = "tutor";
        this.fake.dsa.switchToTutoring(session.id);
        this.queueFeedback(session);
        return null;
      default:
        if (!live) return error(409, "conflict", "This interview has already finished.");
        this.end(session, "owner");
        return null;
    }
  }

  private end(session: FakeSession, reason: string, at = new Date(this.clock).toISOString()) {
    Object.assign(session, { state: "ended", deadline_at: null, end_reason: reason, ended_at: at });
    session.events.push({ kind: "end", question_id: session.question_ids[session.current_index] ?? null, detail: reason, at });
    this.queueFeedback(session);
  }

  private queueFeedback(session: FakeSession) {
    const asked = session.question_ids.slice(0, session.current_index + 1);
    const reviews = asked.map((questionId, i): InterviewReview => {
      const base = this.nextFeedback?.[i] ?? {
        state: "queued" as const, summary: null, gap: null, help: { hints: 0, clarifications: 0, help: 0 }, problem: null,
        attempt_id: null, feedback_id: null, recall_item_id: null, scores: [], updated_at: new Date(this.clock).toISOString(),
      };
      const hints = session.events.filter((e) => e.kind === "hint" && e.question_id === questionId).length;
      return { ...base, id: this.fake.nextId("rv"), question_id: questionId, question_text: this.questions.find((q) => q.id === questionId)?.text ?? "", help: { ...base.help, hints } };
    });
    this.feedback.set(session.id, { session_id: session.id, reviews, delivery: this.nextDelivery });
  }

  private expire(session: FakeSession) {
    if (session.state === "running" && session.deadline_at && Date.parse(session.deadline_at) <= this.clock) {
      this.end(session, "timebox", session.deadline_at);
    }
  }

  private left(session: FakeSession): number {
    if (session.state === "running" && session.deadline_at) return Math.max(0, Math.floor((Date.parse(session.deadline_at) - this.clock) / 1000));
    return session.state === "paused" ? session.left : 0;
  }

  private view(session: FakeSession): InterviewSession {
    const { question_ids, current_index, left: _left, ...rest } = session;
    const live = session.state === "running" || session.state === "paused";
    const currentId = live ? question_ids[current_index] : undefined;
    const current = currentId ? this.questions.find((q) => q.id === currentId) : undefined;
    return {
      ...rest,
      events: [...session.events],
      remaining_seconds: this.left(session),
      question_count: question_ids.length,
      question_number: Math.min(current_index + 1, question_ids.length),
      question: current ? { id: current.id, text: current.text } : null,
      hints_used: session.events.filter((e) => e.kind === "hint").length,
    };
  }
}
