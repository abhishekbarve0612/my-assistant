/**
 * The fake API's coaching, learning, reminder, and Me routes (workstreams C and D), kept apart
 * from the rest of the fake. It mirrors the backend's rules closely enough for the views:
 * one plan per workspace and date, sized to the minutes given, and evidence that is never
 * stronger than what was observed.
 */

import type {
  Action,
  Attempt,
  Bookmark,
  SessionRecap,
  CatchUpCard,
  CheckIn,
  DailyPlan,
  Goal,
  MentorSuggestion,
  PlanItem,
  Practice,
  RecallItem,
  Reflection,
  Reminder,
  ReminderSettings,
  RoutineItem,
} from "./contracts";
import type { FakeServer } from "./fake";

type Body = Record<string, unknown> | null;

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string, details: Record<string, unknown> = {}) =>
  json({ code, message, retryable: false, details }, status);

const CARE_RESPONSE = "I'm really glad you told me, and I'm taking it seriously. You don't have to carry this alone. "
  + "Are you safe right now? Please reach out to someone you trust today, or talk to a trained person at Tele-MANAS on 14416.";
const KEEP = new Set(["accepted", "in_progress", "completed"]);
const RECALL_MINUTES = 2;

export class FakeLearning {
  /** Minutes a day from About me's weekly availability; null means none is set. */
  availability: number | null = 30;
  today = "2026-10-22";
  goals: Goal[] = [];
  plans = new Map<string, { plan: DailyPlan; revisions: number }>();
  recall: RecallItem[] = [];
  attempts: Attempt[] = [];
  bookmarks = new Map<string, Bookmark>();
  recap: SessionRecap | null = null;
  catchUp: CatchUpCard | null = null;
  reminders: Reminder[] = [];
  reminderSettings: ReminderSettings = {
    quiet_start: "22:00", quiet_end: "08:00", max_action_reminders: 3, browser_notifications: false,
    morning_prompt: null, weekly_checkin_day: 6, weekly_checkin_time: "19:00", commission_time: "18:00",
    evening_summary_time: "18:00",
  };
  routine: RoutineItem[] = [
    { id: "ri-eye", kind: "eye_break", schedule: { every_minutes: 60 }, enabled: false, title: "Eye break", revision: "1" },
    { id: "ri-stretch", kind: "stretch", schedule: { every_minutes: 90 }, enabled: false, title: "Stand and stretch", revision: "1" },
    { id: "ri-lunch", kind: "lunch", schedule: { anchor: "lunch" }, enabled: false, title: "Lunch", revision: "1" },
    { id: "ri-wind", kind: "wind_down", schedule: { anchor: "sleep", minutes_before: 60 }, enabled: false, title: "Wind down", revision: "1" },
  ];
  practices: Practice[] = [];
  suggestions: MentorSuggestion[] = [];
  reflections: Reflection[] = [];
  checkin: CheckIn | null = null;
  signals: { target_kind: string; target_id: string; useful: boolean }[] = [];

  constructor(private readonly fake: FakeServer) {}

  addGoal(workspaceId: string, title: string, personal: boolean): Goal {
    const goal: Goal = { id: this.fake.nextId("g"), workspace_id: workspaceId, title, personal, state: "active", revision: "1", created_at: this.fake.now(), updated_at: this.fake.now() };
    this.goals.push(goal);
    return goal;
  }

  addAttempt(workspaceId: string, input: { prompt: string; answer: string; feedback?: { text: string; rubric: string } }): Attempt {
    const id = this.fake.nextId("at");
    const attempt: Attempt = {
      id, workspace_id: workspaceId, study_session_id: null, action_id: null, prompt: input.prompt, answer: input.answer, hints_used: 0,
      evidence_type: /^\s*```/m.test(input.answer) ? "artifact_submitted" : "self_report", source_refs: [], created_at: this.fake.now(),
      feedback: input.feedback ? [{ id: this.fake.nextId("fb"), attempt_id: id, text: input.feedback.text, rubric: input.feedback.rubric, origin: "model", created_at: this.fake.now(), disputed: false, disputes: [] }] : [],
      repair: null,
    };
    this.attempts.unshift(attempt);
    return attempt;
  }

  route(method: string, path: string, query: URLSearchParams, body: Body): Response | null {
    const m = (pattern: RegExp) => path.match(pattern);
    let match: RegExpMatchArray | null;
    const fake = this.fake;

    // Goals.
    if ((match = m(/^\/workspaces\/([^/]+)\/goals$/))) {
      const workspaceId = match[1];
      if (method === "GET") return json({ items: this.goals.filter((g) => g.workspace_id === workspaceId) });
      return fake.once(body, "goal.create", { workspaceId, title: body?.title, personal: body?.personal }, 201,
        () => this.addGoal(workspaceId, String(body?.title ?? ""), Boolean(body?.personal)));
    }
    if ((match = m(/^\/goals\/([^/]+)\/transitions$/))) {
      const goal = this.goals.find((g) => g.id === match![1]);
      if (!goal) return error(404, "not_found", "That goal was not found.");
      if (body?.expected_revision !== goal.revision) return error(409, "stale_revision", "That goal changed.");
      goal.state = body?.state as Goal["state"];
      goal.revision = String(Number(goal.revision) + 1);
      return json(goal);
    }

    // Actions beyond transitions.
    if ((match = m(/^\/actions\/([^/]+)\/shrink$/))) {
      const action = fake.actions.find((a) => a.id === match![1]);
      if (!action) return error(404, "not_found", "That action was not found.");
      if (body?.expected_revision !== action.revision) return error(409, "stale_revision", "That item changed.");
      if (!action.smaller_version) return error(409, "conflict", "This action has no smaller version.");
      Object.assign(action, { title: action.smaller_version, minutes: action.smaller_minutes ?? Math.ceil(action.minutes / 2), smaller_version: null, smaller_minutes: null, revision: `${action.revision}+` });
      return json(action);
    }

    // Daily plans.
    if ((match = m(/^\/workspaces\/([^/]+)\/daily-plans$/))) {
      const workspaceId = match[1];
      const date = String(body?.local_date ?? this.today);
      const key = `${workspaceId}:${date}`;
      const stored = this.plans.get(key);
      if (body?.available_minutes === undefined && body?.local_date === undefined) {
        if (stored) return json(stored.plan, 201);
        if (this.availability === null) return error(422, "invalid", "How many minutes do you have today? No weekly availability is set.");
        return json(this.build(workspaceId, date, this.availability, null), 201);
      }
      if ((stored?.plan.revision ?? null) !== (body?.expected_revision ?? null)) {
        return error(409, "stale_revision", "Today's plan changed since you last saw it.", { current_revision: stored?.plan.revision ?? null });
      }
      return fake.once(body, "plan.save", { key, minutes: body?.available_minutes, revision: body?.expected_revision }, 201,
        () => this.build(workspaceId, date, Number(body?.available_minutes), stored?.plan ?? null));
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/daily-plans\/([^/]+)$/))) {
      const stored = this.plans.get(`${match[1]}:${match[2]}`);
      return stored ? json(stored.plan) : error(404, "not_found", "There is no plan for that day.");
    }

    // Weekly check-in.
    if (method === "GET" && /^\/weekly-checkins\/[^/]+$/.test(path)) return this.checkin && path.endsWith(`/${this.checkin.id}`) ? json(this.checkin) : error(404, "not_found", "Check-in not found.");
    if (path === "/weekly-checkins" && method === "POST") {
      this.checkin ??= {
        id: fake.nextId("wc"), week_start: "2026-10-19", created_at: fake.now(),
        summary: { goals: this.goals.map((g) => ({ goal_id: g.id, title: g.title, personal: g.personal, state: g.state, completed: [], dropped: ["Walk 20 minutes"] })), todos: { completed: [], dropped: [] }, focus: [] },
        proposals: this.goals.filter((g) => g.personal && g.state === "active").map((g) => ({ id: fake.nextId("cp"), goal_id: g.id, change: "paused", reason: "Nothing on this goal was finished this week. Pausing it, or choosing a smaller step, may fit better.", state: "suggested", decided_at: null })),
      };
      return json(this.checkin, 201);
    }
    if ((match = m(/^\/weekly-checkins\/([^/]+)\/proposals\/([^/]+)\/(accept|decline)$/))) {
      const proposal = this.checkin?.proposals.find((p) => p.id === match![2]);
      if (!proposal) return error(404, "not_found", "That proposal was not found.");
      proposal.state = match[3] === "accept" ? "accepted" : "declined";
      proposal.decided_at = fake.now();
      if (proposal.state === "accepted") { const goal = this.goals.find((g) => g.id === proposal.goal_id); if (goal) goal.state = proposal.change; }
      return json(proposal);
    }

    // Reminders.
    if (path === "/reminders/catch-up") return json({ card: this.catchUp });
    if ((match = m(/^\/reminders\/catch-up\/([^/]+)\/dismiss$/))) { this.catchUp = null; return json({ ok: true }); }
    if ((match = m(/^\/reminders\/catch-up\/([^/]+)\/items\/([^/]+)\/dismiss$/))) {
      const items = this.catchUp?.items.filter((item) => item.reminder_id !== match![2]) ?? [];
      this.catchUp = this.catchUp && items.length ? { ...this.catchUp, items } : null;
      return json({ ok: true });
    }
    if (path === "/reminders/settings") {
      if (method === "GET") return json(this.reminderSettings);
      const { request_id: _id, ...changes } = body ?? {};
      this.reminderSettings = { ...this.reminderSettings, ...changes };
      return json(this.reminderSettings);
    }
    if (path === "/reminders" && method === "GET") return json({ items: this.reminders.filter((r) => !query.get("state") || r.state === query.get("state")) });

    // Attempts, feedback, repairs, and signals.
    if ((match = m(/^\/workspaces\/([^/]+)\/attempts$/))) {
      const workspaceId = match[1];
      if (method === "GET") return json({ items: this.attempts.filter((a) => a.workspace_id === workspaceId) });
      return fake.once(body, "attempt.record", { workspaceId, prompt: body?.prompt, answer: body?.answer }, 201, () => {
        const attempt = this.addAttempt(workspaceId, { prompt: String(body?.prompt ?? ""), answer: String(body?.answer ?? "") });
        attempt.hints_used = Number(body?.hints_used ?? 0);
        attempt.action_id = (body?.action_id as string | null) ?? null;
        return { id: attempt.id, evidence_type: attempt.evidence_type, feedback: null, repair_action_id: null };
      });
    }
    if ((match = m(/^\/attempts\/([^/]+)$/))) {
      const attempt = this.attempts.find((a) => a.id === match![1]);
      return attempt ? json(attempt) : error(404, "not_found", "That attempt was not found.");
    }
    if ((match = m(/^\/attempt-feedback\/([^/]+)\/dispute$/))) {
      const feedback = this.attempts.flatMap((a) => a.feedback).find((f) => f.id === match![1]);
      if (!feedback) return error(404, "not_found", "That feedback was not found.");
      const dispute = { id: fake.nextId("d"), reason: String(body?.reason ?? ""), created_at: fake.now() };
      feedback.disputed = true;
      feedback.disputes.push(dispute);
      return json({ ...dispute, target_kind: "attempt_feedback", target_id: feedback.id }, 201);
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/repairs$/))) {
      return json({ items: this.attempts.filter((a) => a.workspace_id === match![1] && a.repair).map((a) => a.repair) });
    }
    if ((match = m(/^\/repairs\/([^/]+)\/(accept|dismiss)$/))) {
      const repair = this.attempts.map((a) => a.repair).find((r) => r?.id === match![1]);
      if (!repair) return error(404, "not_found", "That repair proposal was not found.");
      repair.state = match[2] === "accept" ? "accepted" : "dismissed";
      return json(repair);
    }
    if (path === "/feedback" && method === "POST") {
      const signal = { target_kind: String(body?.target_kind), target_id: String(body?.target_id), useful: Boolean(body?.useful) };
      this.signals = [...this.signals.filter((s) => s.target_kind !== signal.target_kind || s.target_id !== signal.target_id), signal];
      return json(signal);
    }

    // Recall.
    if ((match = m(/^\/workspaces\/([^/]+)\/recall-items\/from$/)) && method === "POST") {
      const origin = { kind: body?.kind === "note" ? "my_note" : "source_location", id: String(body?.id) };
      if (this.recall.some((r) => r.origin.id === origin.id)) return error(409, "conflict", "Questions from this version were already proposed. Edit it, or look in Recall for the ones waiting for your OK.");
      for (let n = 1; n <= 3; n++) this.recall.push({ id: `recall-from-${origin.id}-${n}`, workspace_id: match[1], question: `Question ${n} from your material?`, answer_hint: "From the text.", origin, interval_days: 1, due_on: null, state: "proposed" });
      return json({ job_id: `job-recall-${origin.id}`, state: "queued" }, 202);
    }
    if ((match = m(/^\/workspaces\/([^/]+)\/recall-items$/))) {
      return json({ items: this.recall.filter((r) => r.workspace_id === match![1] && (!query.get("state") || r.state === query.get("state"))) });
    }
    if (path === "/recall-items/due") {
      const workspaceId = query.get("workspace_id");
      return json({ items: this.recall.filter((r) => r.state === "active" && r.due_on !== null && r.due_on <= this.today && (!workspaceId || r.workspace_id === workspaceId)) });
    }
    if ((match = m(/^\/recall-items\/([^/]+)\/(accept|dismiss|results|pin|slow-down|retire)$/))) {
      const item = this.recall.find((r) => r.id === match![1]);
      if (!item) return error(404, "not_found", "That recall item was not found.");
      if (match[2] === "accept") Object.assign(item, { state: "active", due_on: this.today });
      else if (match[2] === "dismiss") item.state = "dismissed";
      else if (match[2] === "pin") item.pinned = Boolean(body?.pinned);
      else if (match[2] === "slow-down") Object.assign(item, { interval_days: Math.max(2, Math.round(item.interval_days * 1.5)), due_on: "2026-10-25" });
      else if (match[2] === "retire") Object.assign(item, { state: "dismissed", retired: true, due_on: null });
      else {
        // V3: right moves up the ladder, partly keeps the gap, wrong goes back to a day.
        const result = (body?.result as string | undefined) ?? (body?.passed ? "right" : "wrong");
        const ladder = [1, 3, 7, 21, 60, 120];
        const gap = item.pinned ? item.interval_days : result === "wrong" ? 1 : result === "partly" ? item.interval_days
          : ladder.find((step) => step > item.interval_days) ?? 120;
        const words = result === "partly" ? "partly right" : result;
        Object.assign(item, { interval_days: gap, due_on: gap === 1 ? "2026-10-23" : "2026-10-24", why: `Last answered ${words} today.` });
      }
      return json(item);
    }

    // Continuity.
    if ((match = m(/^\/workspaces\/([^/]+)\/bookmark$/)) && method === "GET") return json({ bookmark: this.bookmarks.get(match[1]) ?? null });
    if (path === "/session-recaps/latest" && method === "GET") return json({ recap: this.recap });
    if ((match = m(/^\/session-recaps\/([^/]+)\/dismiss$/)) && method === "POST") {
      if (this.recap?.id === match[1]) this.recap = null;
      return json({ dismissed: true });
    }

    // Me.
    if (path === "/routine-items" && method === "GET") return json({ items: this.routine });
    if ((match = m(/^\/routine-items\/([^/]+)$/)) && method === "PATCH") {
      const item = this.routine.find((r) => r.id === match![1]);
      if (!item) return error(404, "not_found", "That routine item was not found.");
      item.enabled = Boolean(body?.enabled);
      item.revision = String(Number(item.revision) + 1);
      return json(item);
    }
    if (path === "/me/practices") {
      if (method === "GET") return json({ items: this.practices });
      const practice: Practice = { id: fake.nextId("pr"), goal_id: String(body?.goal_id), title: String(body?.title), minutes: Number(body?.minutes), smaller_version: String(body?.smaller_version), smaller_minutes: Number(body?.smaller_minutes), state: "active", created_at: fake.now() };
      this.practices.push(practice);
      return json(practice, 201);
    }
    if ((match = m(/^\/me\/practices\/([^/]+)\/(pause|resume)$/))) {
      const practice = this.practices.find((p) => p.id === match![1]);
      if (!practice) return error(404, "not_found", "That practice was not found.");
      practice.state = match[2] === "pause" ? "paused" : "active";
      return json(practice);
    }
    if (path === "/me/suggestions" && method === "POST") {
      if (!this.suggestions.length) {
        this.suggestions = this.practices.filter((p) => p.state === "active").map((p) => ({ id: fake.nextId("ms"), goal_id: p.goal_id, text: p.title, minutes: p.minutes, smaller_version: p.smaller_version, kind: "practice", state: "suggested", local_date: this.today, practice_id: p.id, action_id: null }));
      }
      return json({ local_date: this.today, items: this.suggestions });
    }
    if ((match = m(/^\/me\/suggestions\/([^/]+)\/(accept|skip|done)$/))) {
      const suggestion = this.suggestions.find((s) => s.id === match![1]);
      if (!suggestion) return error(404, "not_found", "That suggestion was not found.");
      suggestion.state = ({ accept: "accepted", skip: "skipped", done: "done" } as const)[match[2] as "accept" | "skip" | "done"];
      return json(suggestion);
    }
    if (path === "/me/signals" && method === "POST") return json({ id: fake.nextId("sg"), kind: body?.kind, goal_id: body?.goal_id ?? null, local_date: this.today }, 201);
    if (path === "/reflections") {
      if (method === "GET") return json({ items: this.reflections });
      const message = String(body?.message ?? "");
      const reflection: Reflection = { id: fake.nextId("rf"), summary: message, next_step: (body?.next_step as string) ?? null, personal: true, care_response: /hopeless|suicid|kill myself|end it all/i.test(message) ? CARE_RESPONSE : null, created_at: fake.now() };
      this.reflections.unshift(reflection);
      return json(reflection, 201);
    }
    return null;
  }

  /** A new plan revision: accepted work already planned stays; then primary, review, stretch. */
  private build(workspaceId: string, date: string, available: number, current: DailyPlan | null): DailyPlan {
    const actions = this.fake.actions;
    const items: PlanItem[] = (current?.items ?? []).filter((i) => i.action_id && KEEP.has(actions.find((a) => a.id === i.action_id)?.state ?? ""));
    let budget = available - items.reduce((sum, i) => sum + i.minutes, 0);
    const fits = (minutes: number) => items.length < 3 && minutes <= budget;
    const place = (action: Action) => {
      const slot = items.some((i) => i.slot === "primary") ? "stretch" : "primary";
      items.push({ slot, action_id: action.id, recall_ids: [], minutes: action.minutes, optional: slot === "stretch" });
      action.planned_on = date;
      budget -= action.minutes;
    };
    if (available > 0) {
      const queue = actions.filter((a) => a.workspace_id === workspaceId && a.kind !== "todo" && !a.personal && !items.some((i) => i.action_id === a.id)
        && ((["accepted", "in_progress"].includes(a.state) && !a.planned_on) || (a.state === "deferred" && a.deferred_until !== null && a.deferred_until <= date)));
      const used = new Set<string>();
      const first = queue.find((a) => fits(a.minutes));
      if (first && !items.some((i) => i.slot === "primary")) { place(first); used.add(first.id); }
      const due = this.recall.filter((r) => r.workspace_id === workspaceId && r.state === "active" && r.due_on !== null && r.due_on <= date);
      const count = Math.min(5, due.length, Math.floor(budget / RECALL_MINUTES));
      if (count > 0 && items.length < 3) { items.push({ slot: "review", action_id: null, recall_ids: due.slice(0, count).map((r) => r.id), minutes: count * RECALL_MINUTES, optional: false }); budget -= count * RECALL_MINUTES; }
      for (const action of queue) if (!used.has(action.id) && fits(action.minutes)) place(action);
    }
    const key = `${workspaceId}:${date}`;
    const stored = this.plans.get(key);
    const revisions = (stored?.revisions ?? 0) + 1;
    const plan: DailyPlan = {
      id: stored?.plan.id ?? this.fake.nextId("dp"), local_date: date, revision: `rev${revisions}`, available_minutes: available,
      action_ids: items.flatMap((i) => (i.action_id ? [i.action_id] : [])), items,
      missed: actions.filter((a) => a.workspace_id === workspaceId && ["accepted", "in_progress"].includes(a.state) && a.planned_on !== null && a.planned_on < date).map((a) => a.id),
    };
    this.plans.set(key, { plan, revisions });
    return plan;
  }
}
