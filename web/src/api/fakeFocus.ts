/**
 * The fake API's V3 Phase D routes: thread intentions, parked tangents, explanation
 * preferences, the decision journal, and repairing an earlier answer. Like the server, the
 * assistant only proposes tangents and preferences, and its better version of an answer comes
 * only after he has tried or asked.
 */

import type { Action, AnswerRewrite, Decision, Intention, IntentionStatus, LookBack, LookBackFigure, Preference, PreferencePreset, Prepared, ReturnBriefData, Tangent } from "./contracts";
import type { FakeServer } from "./fake";

type Body = Record<string, unknown> | null;

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string) =>
  json({ code, message, retryable: false, details: {} }, status);

const STATUS_WORDS: Record<IntentionStatus, string> = { open: "not marked yet", met: "done", partly: "partly done", not_met: "not done" };
export const PRESETS: Record<PreferencePreset, string> = {
  shorter: "Keep answers shorter.",
  longer: "Go into more depth.",
  more_examples: "Use more concrete examples.",
  code_first: "Show the code first, then explain it.",
  diagrams: "Explain with a simple diagram (text or Mermaid) where it helps.",
  analogies: "Use an everyday analogy for new ideas.",
  step_by_step: "Go step by step and check understanding before moving on.",
};

export class FakeFocus {
  intentions = new Map<string, Intention>();
  tangents: Tangent[] = [];
  preferences: Preference[] = [];
  decisions: Decision[] = [];
  rewrites: AnswerRewrite[] = [];
  /** Background preparations (V3 Phase F); tests add ready ones. */
  prepared: Prepared[] = [];
  lookbackEvery = 30;
  lookbacks: LookBack[] = [];
  /** The figures the next look-back reports; tests set them. */
  nextLookBack: LookBackFigure[] = [];
  /** The brief shown on return, per workspace; tests set it. */
  returnBriefs = new Map<string, ReturnBriefData>();
  /** The assistant's next better version of an answer; without it, there's no model. */
  nextRewrite: { text: string; notes: { quote: string; change: string }[] } | null = null;

  constructor(private readonly fake: FakeServer) {}

  /** The assistant's offer to park something, as the park_tangent tool leaves it. */
  offerTangent(threadId: string, text: string, messageId: string | null = null): Tangent {
    return this.addTangent(threadId, text, messageId, "assistant");
  }

  proposePreference(workspaceId: string, wish: { preset?: PreferencePreset; text?: string }, origin: Preference["origin"] = "assistant"): Preference {
    const text = wish.preset ? PRESETS[wish.preset] : String(wish.text ?? "").trim();
    const same = this.preferences.find((p) => p.workspace_id === workspaceId && p.text === text && ["proposed", "active"].includes(p.state));
    if (same) return same;
    const item: Preference = { id: this.fake.nextId("pref"), workspace_id: workspaceId, preset: wish.preset ?? null, text, state: "proposed", origin, message_id: null, created_at: this.fake.now() };
    this.preferences.push(item);
    return item;
  }

  route(method: string, path: string, query: URLSearchParams, body: Body): Response | null {
    let match: RegExpMatchArray | null;
    const m = (re: RegExp) => path.match(re);

    if ((match = m(/^\/threads\/([^/]+)\/intention(\/close)?$/))) {
      const thread = this.fake.threads.find((t) => t.id === match![1]);
      if (!thread) return error(404, "not_found", "That thread was not found.");
      if (method === "GET") return json({ intention: this.intentions.get(thread.id) ?? null });
      if (match[2]) {
        const current = this.intentions.get(thread.id);
        if (!current) return error(409, "conflict", "This thread has no intention to mark.");
        const status = body?.status as IntentionStatus;
        Object.assign(current, { status, status_text: STATUS_WORDS[status], closed_at: this.fake.now() });
        return json(current);
      }
      const text = String(body?.text ?? "").trim();
      if (!text) return error(422, "invalid", "Write what you want from this session.");
      const made: Intention = { thread_id: thread.id, workspace_id: thread.workspace_id, text, status: "open", status_text: STATUS_WORDS.open, created_at: this.fake.now(), closed_at: null };
      this.intentions.set(thread.id, made);
      return json(made);
    }
    if ((match = m(/^\/threads\/([^/]+)\/tangents$/))) {
      if (!this.fake.threads.some((t) => t.id === match![1])) return error(404, "not_found", "That thread was not found.");
      const text = String(body?.text ?? "").trim();
      if (!text) return error(422, "invalid", "Say what to park.");
      const made = this.addTangent(match[1], text, (body?.message_id as string | null) ?? null, "owner");
      made.state = "parked";
      return json(made, 201);
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/tangents$/))) {
      const thread = query.get("thread_id");
      return json({ items: this.tangents.filter((t) => t.workspace_id === match![1] && ["proposed", "parked"].includes(t.state) && (!thread || t.thread_id === thread)) });
    }
    if ((match = m(/^\/tangents\/([^/]+)\/(decide|convert)$/))) {
      const tangent = this.tangents.find((t) => t.id === match![1]);
      if (!tangent) return error(404, "not_found", "That tangent was not found.");
      if (match[2] === "decide") {
        const moves: Record<string, [Tangent["state"][], Tangent["state"]]> = { park: [["proposed"], "parked"], dismiss: [["proposed", "parked"], "dismissed"], done: [["parked"], "done"] };
        const [from, to] = moves[String(body?.action)] ?? [[], tangent.state];
        if (tangent.state !== to && !from.includes(tangent.state)) return error(409, "conflict", `This tangent is already ${tangent.state}.`);
        tangent.state = to;
        return json(tangent);
      }
      if (tangent.state !== "parked") return error(409, "conflict", "Park it first.");
      const to = body?.to === "thread" ? "thread" : "todo";
      const id = to === "thread" ? this.fake.addThread(tangent.workspace_id, tangent.text).id : this.addTodo(tangent).id;
      Object.assign(tangent, { state: "converted", converted_kind: to, converted_id: id });
      return json(tangent);
    }

    if ((match = m(/^\/workspaces\/([^/]+)\/preferences$/))) {
      if (method === "GET") return json({ items: this.preferences.filter((p) => p.workspace_id === match![1] && ["proposed", "active"].includes(p.state)) });
      const preset = body?.preset as PreferencePreset | undefined;
      if (preset && !(preset in PRESETS)) return error(422, "invalid", `Unknown preference: ${preset}.`);
      if (!preset && !String(body?.text ?? "").trim()) return error(422, "invalid", "Write the preference.");
      return json(this.proposePreference(match[1], { preset, text: body?.text as string | undefined }, "owner"), 201);
    }
    if ((match = m(/^\/preferences\/([^/]+)\/decide$/))) {
      const item = this.preferences.find((p) => p.id === match![1]);
      if (!item) return error(404, "not_found", "That preference was not found.");
      const moves: Record<string, [Preference["state"], Preference["state"]]> = { confirm: ["proposed", "active"], dismiss: ["proposed", "dismissed"], remove: ["active", "removed"] };
      const [from, to] = moves[String(body?.action)];
      if (item.state !== to && item.state !== from) return error(409, "conflict", `This preference is already ${item.state}.`);
      if (to === "active" && item.state !== to && this.preferences.filter((p) => p.workspace_id === item.workspace_id && p.state === "active").length >= 8) {
        return error(409, "conflict", "A workspace keeps at most 8. Remove one first.");
      }
      item.state = to;
      return json(item);
    }

    if ((match = m(/^\/workspaces\/([^/]+)\/decisions$/))) {
      if (method === "GET") return json({ items: this.decisions.filter((d) => d.workspace_id === match![1]) });
      return this.saveDecision(match[1], body);
    }
    if ((match = m(/^\/decisions\/([^/]+)(\/review)?$/))) {
      const decision = this.decisions.find((d) => d.id === match![1]);
      if (!decision) return error(404, "not_found", "That decision was not found.");
      if (!match[2]) return json(decision);
      if (decision.state === "reviewed") return error(409, "conflict", "This decision is already reviewed.");
      const held = (body?.assumptions_held as boolean[] | undefined) ?? [];
      if (held.length !== decision.assumptions.length) return error(422, "invalid", "Say for each assumption whether it held.");
      if (!String(body?.outcome ?? "").trim()) return error(422, "invalid", "What happened is required.");
      Object.assign(decision, {
        state: "reviewed", outcome: String(body?.outcome).trim(), reviewed_at: this.fake.now(),
        assumptions: decision.assumptions.map((a, i) => ({ ...a, held: held[i] })),
      });
      const todo = this.fake.actions.find((a) => a.id === decision.review_action_id);
      if (todo && ["accepted", "in_progress"].includes(todo.state)) todo.state = "completed";
      return json(decision);
    }

    if ((match = m(/^\/workspaces\/([^/]+)\/return-brief$/))) return json({ brief: this.returnBriefs.get(match[1]) ?? null });
    if (path === "/lookbacks/settings") {
      if (method === "PUT") this.lookbackEvery = Number(body?.every_days ?? 30);
      return json({ every_days: this.lookbackEvery });
    }
    if (path === "/lookbacks") {
      if (method === "GET") return json({ items: this.lookbacks });
      const made: LookBack = { id: this.fake.nextId("lb"), period_start: "2026-09-23", period_end: "2026-10-22", origin: "owner", created_at: this.fake.now(), figures: this.nextLookBack };
      this.lookbacks.unshift(made);
      return json(made, 201);
    }
    if (path === "/preparations") {
      const workspace = query.get("workspace_id");
      return json({ items: this.prepared.filter((p) => p.state === "ready" && (!workspace || p.workspace_id === workspace)) });
    }
    if ((match = m(/^\/preparations\/([^/]+)\/dismiss$/))) {
      const item = this.prepared.find((p) => p.id === match![1]);
      if (!item) return error(404, "not_found", "That preparation was not found.");
      item.state = "dismissed";
      return json(item);
    }
    if ((match = m(/^\/attempts\/([^/]+)\/(revisions|rewrite)$/))) {
      const attempts = this.fake.learning.attempts;
      const original = attempts.find((a) => a.id === match![1]);
      if (!original) return error(404, "not_found", "That attempt was not found.");
      if (match[2] === "revisions") {
        const made = this.fake.learning.addAttempt(original.workspace_id, { prompt: original.prompt, answer: String(body?.answer ?? "") });
        Object.assign(made, { hints_used: Number(body?.hints_used ?? 0), revises_id: original.id, revised_by: [], action_id: original.action_id });
        original.revised_by = [...(original.revised_by ?? []), made.id];
        return json(made, 201);
      }
      if (method === "GET") return json({ rewrite: this.rewrites.filter((r) => r.attempt_id === original.id).at(-1) ?? null });
      if (original.revises_id) return error(422, "invalid", "Ask about the original answer, not a revision.");
      const tried = Boolean(original.revised_by?.length);
      if (!tried && !body?.asked) return error(409, "conflict", "Try improving it yourself first, or say you'd rather see a version.");
      const next = this.nextRewrite;
      const rewrite: AnswerRewrite = {
        id: this.fake.nextId("rw"), attempt_id: original.id, after: tried ? "tried" : "asked", created_at: this.fake.now(), problem: null,
        ...(next ? { state: "ready", text: next.text, notes: next.notes } : { state: "no_model", text: null, notes: [] }),
      };
      this.rewrites.push(rewrite);
      return json({ rewrite }, 202);
    }
    return null;
  }

  addPrepared(workspaceId: string, overrides: Partial<Prepared>): Prepared {
    const item: Prepared = {
      id: this.fake.nextId("prep"), workspace_id: workspaceId, goal_id: "g1", goal_title: "Pass the Java interview", action_id: null,
      action_title: null, kind: "reference", target_id: "t1", target_label: null, state: "ready", reason: null, result: {},
      local_date: "2026-10-22", created_at: this.fake.now(), ...overrides,
    };
    this.prepared.push(item);
    return item;
  }

  private addTangent(threadId: string, text: string, messageId: string | null, origin: Tangent["origin"]): Tangent {
    const thread = this.fake.threads.find((t) => t.id === threadId)!;
    const made: Tangent = {
      id: this.fake.nextId("tg"), workspace_id: thread.workspace_id, thread_id: threadId, message_id: messageId, text,
      state: "proposed", origin, converted_kind: null, converted_id: null, created_at: this.fake.now(),
    };
    this.tangents.push(made);
    return made;
  }

  private addTodo(source: { workspace_id: string; text: string }, due: string | null = null, reason = "You parked this in a conversation."): Action {
    const action: Action = {
      id: this.fake.nextId("act"), workspace_id: source.workspace_id, kind: "todo", goal_id: null, title: source.text.slice(0, 200), reason,
      minutes: 15, finish_condition: "Done when you've looked into it.", smaller_version: null, smaller_minutes: null, state: "accepted",
      deferred_until: null, due_at: due, personal: false, refs: [], origin_message_id: null, created_by: "owner", planned_on: null,
      revision: "1", created_at: this.fake.now(), updated_at: this.fake.now(),
    };
    this.fake.actions.push(action);
    return action;
  }

  private saveDecision(workspaceId: string, body: Body): Response {
    const list = (value: unknown) => (Array.isArray(value) ? value.map((v) => String(v).trim()).filter(Boolean) : []);
    const question = String(body?.question ?? "").trim();
    const assumptions = list(body?.assumptions);
    const options = list(body?.options);
    const chosen = String(body?.chosen ?? "").trim();
    if (!question) return error(422, "invalid", "The question is required.");
    if (!assumptions.length) return error(422, "invalid", "Write down at least one assumption.");
    if (!options.length) return error(422, "invalid", "Write down at least one option.");
    if (!options.includes(chosen)) return error(422, "invalid", "The choice must be one of the options.");
    const reviewOn = (body?.review_on as string | null) ?? null;
    const decision: Decision = {
      id: this.fake.nextId("dec"), workspace_id: workspaceId, thread_id: (body?.thread_id as string | null) ?? null, question,
      assumptions: assumptions.map((text) => ({ text, held: null })), options, chosen, experiment: String(body?.experiment ?? ""),
      expected: String(body?.expected ?? ""), review_on: reviewOn, review_action_id: null, outcome: null, state: "decided",
      created_at: this.fake.now(), reviewed_at: null,
    };
    if (reviewOn) {
      decision.review_action_id = this.addTodo({ workspace_id: workspaceId, text: `Review your decision: ${question}` },
        `${reviewOn}T03:30:00Z`, "You set this review date in your decision journal.").id;
    }
    this.decisions.unshift(decision);
    return json(decision, 201);
  }
}
