/** Deterministic DSA routes for the existing fake API. No network, model, or code execution. */
import type { FakeServer } from "./fake";
import type { DsaCase, DsaEvent, DsaLogEntry, DsaMarks, DsaProblem, DsaRevisitData, DsaSession, DsaStart, DsaVerdict } from "./dsaTypes";
import type { InterviewSession } from "./contracts";

const json = (body: unknown, status = 200) => Response.json(body, { status });
const error = (code: string, message: string, status = 409) => json({ code, message }, status);
const TITLES = ["Read", "Key points", "Constraints and ranges", "Examples and edge cases", "Brute force", "Better approach", "Plan, then code", "Dry run and break it", "Complexity, with reasons", "Explain it like an interview", "Wrap up"];
const KEYS = ["read", "key_points", "constraints", "examples", "brute_force", "better", "code", "break_it", "complexity", "explain", "wrap_up"];
const emptyMarks = (): DsaMarks => ({ solution: { verdict: "not_reached", note: "", quote: "" }, reasoning: { verdict: "not_reached", note: "", quote: "" }, explanation: { verdict: "not_reached", note: "", quote: "" } });

export class FakeDsa {
  problems: DsaProblem[] = [];
  sessions: DsaSession[] = [];
  revisits: DsaRevisitData[] = [];
  private eventId = 0;
  private ownerReceipts = new Map<string, string>();
  constructor(private readonly fake: FakeServer) {}

  addProblem(overrides: Partial<DsaProblem> = {}): DsaProblem {
    const problem: DsaProblem = {
      id: this.fake.nextId("dp"), origin: "leetcode", number: 485, slug: "max-consecutive-ones", title: "Max Consecutive Ones", label: "485. Max Consecutive Ones",
      difficulty: "Easy", premium: false, url: "https://leetcode.com/problems/max-consecutive-ones/", brief_state: "no_model",
      statement: "Given a binary array nums, return the maximum number of consecutive 1s in the array.",
      examples: [{ input: "nums = [1,1,0,1,1,1]", output: "3", explanation: "The last three entries are consecutive ones." }],
      constraints: ["1 <= nums.length <= 10^5", "nums[i] is either 0 or 1."], tags: ["Array"], hints: ["Track a running count."], similar: [], starter: { java: "class Solution {\n    public int findMaxConsecutiveOnes(int[] nums) {\n    }\n}" },
      budget: { size: { n: 100000, label: "10^5", line: "1 <= nums.length <= 10^5" }, fits: "O(n log n)", fits_steps: "1.7 x 10^6", too_slow: "O(n²)", too_slow_steps: "10^10", usually: "Sort or scan", notes: [], assumed: [] }, ...overrides,
    };
    this.problems.push(problem); return problem;
  }

  private event(session: DsaSession, kind: string, detail: string, data: Record<string, unknown> = {}, category: string | null = null): DsaEvent {
    const event = { id: ++this.eventId, kind, detail, data, category, step: session.step, after_ordinal: this.fake.messages.filter((m) => m.thread_id === session.thread_id).at(-1)?.ordinal ?? 0, at: this.fake.now() };
    session.events.push(event); return event;
  }

  switchToTutoring(interviewId: string) {
    const session = this.sessions.find(s => s.interview_session_id === interviewId && s.state === "active");
    if (!session || session.mode !== "interview") return;
    const fromStyle = session.style;
    this.event(session, "back", "Continued as tutoring.", {transition: "interview_to_tutor", from_mode: "interview", from_style: fromStyle});
    session.mode = "tutor"; session.style = null; session.step = 1;
    session.controls = {...session.controls, guarded_skip: true, skip_available: true, owner_receipts: true, coordinated_tutoring: false};
    session.steps = TITLES.map((title,i) => ({number:i+1,key:KEYS[i],title,state:i===0?"current":"open"}));
    const thread = this.fake.threads.find(t => t.id === session.thread_id); if (thread) thread.role = "dsa_tutor";
  }

  private async view(session: DsaSession): Promise<DsaSession> {
    if (session.interview_session_id) {
      const response = this.fake.interview.route("GET", `/interview/sessions/${session.interview_session_id}`, new URLSearchParams(), null);
      if (response?.ok) session.interview = await response.json() as InterviewSession;
    }
    const shown = session.state === "ended" || session.style !== "real";
    return { ...session, events: session.events.filter((e) => shown || e.kind !== "flag"), flags: shown ? session.flags : [] };
  }

  private log(session: DsaSession): DsaLogEntry {
    return { session_id: session.id, thread_id: session.thread_id, problem_id: session.problem.id, label: session.problem.label, difficulty: session.problem.difficulty,
      tags: session.problem.tags, mode: session.mode, style: session.style, pen_paper: session.pen_paper, state: session.state, steps_reached: session.mode === "tutor" ? session.step : null,
      hints: 0, strongest_hint: {}, flags: session.flags.filter((f) => f.category !== "good_move").length, verdict: session.recap?.facts.verdict ?? null,
      marks: { solution: "not_reached", reasoning: "not_reached", explanation: "not_reached" }, minutes: session.recap?.facts.minutes ?? null, created_at: session.created_at };
  }

  async route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Promise<Response> {
    const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
    if (path === "/dsa/log") return json({ items: this.sessions.slice().reverse().slice(0, Number(query.get("limit") ?? 50)).map((s) => this.log(s)) });
    if (path === "/dsa/habits") return json({ items: [] });
    if (path === "/dsa/revisits") return json({ items: this.revisits.slice(0, 1) });
    if (parts[1] === "revisits" && parts[3] === "dismiss") {
      const index = this.revisits.findIndex((r) => r.id === parts[2]);
      if (index < 0) return error("not_found", "That re-solve was not found.", 404);
      this.revisits.splice(index, 1); return json({ dismissed: parts[2] });
    }
    if (path === "/dsa/problems" && method === "GET") return json({ items: this.problems.map(({ id, origin, number, slug, title, label, difficulty, premium, url, brief_state }) => ({ id, origin, number, slug, title, label, difficulty, premium, url, brief_state })) });
    if (path === "/dsa/problems/open") {
      const ref = String(body?.ref ?? "").trim();
      const problem = this.problems.find((p) => p.id === ref || String(p.number) === ref || p.url === ref || p.title.toLowerCase() === ref.toLowerCase());
      if (problem) return json({ found: true, cached: true, problem });
      if (/485|max-consecutive-ones|max consecutive ones/i.test(ref)) return json({ found: true, cached: false, problem: this.addProblem() });
      return json({ found: false, failure: { reason: "unreachable", message: "The preview uses saved problems. Paste a statement to practise another one.", ways: [{ way: "paste", text: "Paste statement" }, { way: "retry", text: "Retry" }], url: null, memory: null, suggestions: [] } });
    }
    if (path === "/dsa/problems/paste" || path === "/dsa/problems/memory") {
      const memory = parts[2] === "memory"; const title = String(body?.title || "Pasted problem");
      if (!memory && !String(body?.text ?? "").trim()) return error("invalid", "Paste the problem statement.", 422);
      return json(this.addProblem({ origin: memory ? "memory" : "paste", title, label: title, difficulty: null, slug: null, url: null, examples: [], starter: {}, number: typeof body?.number === "number" ? body.number : null, statement: memory ? "Read the exact statement and constraints from your screen." : String(body?.text), constraints: [], tags: [], hints: [], budget: { size: null, fits: null, fits_steps: null, too_slow: null, too_slow_steps: null, usually: "", notes: [], assumed: [] } }), 201);
    }
    if (parts[1] === "problems" && parts[2]) {
      const problem = this.problems.find((p) => p.id === parts[2]);
      if (!problem) return error("not_found", "That problem was not found.", 404);
      if (parts[3] === "brief") { problem.brief_state = "no_model"; return json(problem, 202); }
      return json(problem);
    }
    if (path === "/dsa/sessions" && method === "POST") {
      const input = body as unknown as DsaStart;
      const problem = this.problems.find((p) => p.id === input.problem_id);
      if (!problem || !this.fake.workspaces.some((w) => w.id === input.workspace_id)) return error("not_found", "Choose a saved problem and learning workspace.", 404);
      let made: DsaSession | undefined;
      const receipt = this.fake.once(body, "dsa.session.start", { ...body, request_id: undefined }, 201, () => {
        const thread = this.fake.addThread(input.workspace_id, `${input.mode === "tutor" ? "Tutor" : "Interview"}: ${problem.label}`, input.mode === "tutor" ? "dsa_tutor" : "interviewer");
        made = { id: this.fake.nextId("ds"), workspace_id: input.workspace_id, thread_id: thread.id, problem, mode: input.mode, style: input.mode === "interview" ? input.style : null,
          guidance: input.guidance, pen_paper: input.pen_paper, language: input.language, state: "active", step: input.mode === "tutor" ? 1 : null,
          controls: { coordinated_tutoring: input.mode === "interview", guarded_skip: input.mode === "tutor", skip_available: input.mode === "tutor", owner_receipts: true },
          steps: input.mode === "tutor" ? TITLES.map((title, i) => ({ number: i + 1, key: KEYS[i], title: input.pen_paper && i === 6 ? "Plan, then write it out" : input.pen_paper && i === 7 ? "Trace it and break it" : title, state: i === 0 ? "current" : "open" })) : [],
          events: [], cases: [], flags: [], brief_state: problem.brief_state, brief: null, recap_state: "none", recap: null, interview_session_id: null, created_at: this.fake.now(), ended_at: null };
        this.sessions.push(made);
        this.fake.addMessage(thread.id, "assistant", "Read the problem, then tell me in your own words what it asks. This is a demonstration reply.", thread.role);
        return made;
      });
      if (made && input.mode === "interview") {
        const question = this.fake.interview.addQuestion(problem.label);
        const response = this.fake.interview.route("POST", "/interview/sessions", query, { ...body, kind: "dsa", question_ids: [question.id], request_id: `${input.request_id}:interview`, timebox_minutes: input.timebox_minutes ?? 25 });
        if (response?.ok) {
          made.interview = await response.json() as InterviewSession; made.interview_session_id = made.interview.id;
          // One canonical thread: the interview service created it; remove the temporary one.
          this.fake.messages = this.fake.messages.filter((m) => m.thread_id !== made!.thread_id);
          this.fake.threads = this.fake.threads.filter((t) => t.id !== made!.thread_id);
          made.thread_id = made.interview.thread_id;
        }
      }
      if (made) return json(await this.view(made), 201);
      const replay = await receipt.json() as DsaSession;
      return receipt.ok ? json(await this.view(this.sessions.find((s) => s.id === replay.id)!), 201) : json(replay, receipt.status);
    }
    const session = this.sessions.find((s) => parts[1] === "threads" ? s.thread_id === parts[2] : s.id === parts[2]);
    if (!session) return error("not_found", "That thread has no practice session.", 404);
    if (method === "GET") return json(await this.view(session));
    if (parts[3] === "recap") { session.recap_state = "no_model"; return json(await this.view(session), 202); }
    const receipted = ["notes", "code", "cases"].includes(parts[3]) && typeof body?.request_id === "string";
    const receiptKey = receipted ? String(body!.request_id) : null;
    const receiptPayload = JSON.stringify({path, body});
    if (receiptKey && this.ownerReceipts.has(receiptKey)) return this.ownerReceipts.get(receiptKey) === receiptPayload ? json(await this.view(session)) : error("request_id_conflict", "This request ID was already used for a different change.");
    const receiptData = receiptKey ? {request_id: receiptKey} : {};
    if (session.state !== "active") return error("session_ended", "This practice session has ended.");
    switch (parts[3]) {
      case "notes":
        if (!String(body?.text ?? "").trim() || String(body?.text).length > 4000) return error("invalid", "Notes must be 1 to 4,000 characters.", 422);
        this.event(session, "note", String(body?.text), receiptData); break;
      case "code":
        if (body?.code) this.event(session, "code", String(body.code), receiptData);
        if (body?.verdict) this.event(session, "verdict", "", { ...receiptData, failing_input: body?.failing_input ?? "" }, String(body.verdict)); break;
      case "step": {
        if (body?.action === "skip") {
          const prior = session.events.find(e => e.kind === "skip" && e.data.request_id === body.request_id);
          if (prior && body.request_id) {
            if (prior.data.expected_step !== body.expected_step || prior.data.expected_event_id !== body.expected_event_id) return error("conflict", "This request ID already belongs to another skip.");
            break;
          }
          if (!body.request_id || body.expected_step !== session.step || body.expected_event_id !== (session.events.at(-1)?.id ?? 0)) return error("conflict", "Practice changed on another device. Refresh before skipping.");
          if (session.mode !== "tutor") return error("invalid", "Steps are for tutor sessions.", 422);
          if (session.controls?.skip_available === false) return error("conflict", "This step is already recorded. Review progress or finish practice.");
          const skipped = session.step!;
          this.event(session, "skip", "Skipped from the step rail.", {request_id: body.request_id, expected_step: body.expected_step, expected_event_id: body.expected_event_id, missed: []});
          session.step = Math.min(skipped + 1, 11);
          session.controls = {...session.controls, skip_available: skipped < 11};
          session.steps = session.steps.map(s => ({...s, state: s.number === session.step ? "current" : s.number === skipped ? "skipped" : s.state}));
          break;
        }
        const n = Number(body?.step); if (n > (session.step ?? 0) || n < 1) return error("invalid", "Go back to an earlier step.");
        session.step = n; session.controls = {...session.controls, skip_available: true}; session.steps = session.steps.map((s) => ({ ...s, state: s.number === n ? "current" : s.number >= n ? "open" : s.state }));
        this.event(session, "back", ""); break;
      }
      case "cases": {
        const found = session.cases.find((c) => c.id === parts[4]); if (!found) return error("not_found", "That case was not found.", 404);
        found.result = body?.result as DsaCase["result"]; found.actual = String(body?.actual ?? ""); this.event(session, "case_result", String(body?.result), { ...receiptData, actual: found.actual }, found.id); break;
      }
      case "end": {
        if (session.interview_session_id) this.fake.interview.route("POST", `/interview/sessions/${session.interview_session_id}/end`, query, { request_id: `${body?.request_id}:interview` });
        session.state = "ended"; session.ended_at = this.fake.now(); this.event(session, "end", ""); session.recap_state = "no_model";
        session.recap = { marks: emptyMarks(), marks_from: "events", summary: "", found_alone: [], needed_help: [], next_time: "", recall_ids: [], habits: [], problem: null,
          facts: { steps: session.steps, help: { strongest: {}, hints: 0, flags: session.flags.length, needed_help: !!session.flags.length }, hints: [], flags: {}, cases: session.cases, checks: {}, marks: emptyMarks(), missed_key_points: [], verdict: (session.events.filter((e) => e.kind === "verdict").at(-1)?.category as DsaVerdict | undefined) ?? null, minutes: 0 } };
        break;
      }
      default: return error("not_found", "That DSA route was not found.", 404);
    }
    if (receiptKey) this.ownerReceipts.set(receiptKey, receiptPayload);
    return json(await this.view(session));
  }
}
