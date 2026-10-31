import recorded from "./__fixtures__/companion-contract.json";
import type { FakeServer } from "./fake";
import type { Habit, Rehearsal } from "./personalCoaching";

export class FakePersonalCoaching {
  enabled = import.meta.env.VITE_COMPANION_PREVIEW === "1";
  habits: Habit[] = []; rehearsals: Rehearsal[] = [];
  constructor(private readonly fake: FakeServer) {}
  route(method: string, path: string, body: Record<string, unknown> | null): Response | undefined {
    const fail = (message: string, status = 422) => Response.json({ code: status === 409 ? "stale_revision" : "invalid", message }, { status });
    const memory = path.match(/^\/memory\/([^/]+)\/explanation$/);
    if (memory) { const found = this.fake.ownerControls.records.find(r => r.id === memory[1]); return found ? Response.json({ ...recorded.memory_explanation, ...found, basis: "legacy_unknown", supporting_refs: [] }) : fail("That memory is unavailable.", 404); }
    if (!path.startsWith("/me/habits") && !path.startsWith("/me/rehearsals")) return;
    if (!this.enabled) return fail("Personal coaching is disabled.", 404);
    const isHabit = path.startsWith("/me/habits");
    if (path === "/me/habits" || path === "/me/rehearsals") {
      if (method === "GET") return Response.json({ items: isHabit ? this.habits : this.rehearsals });
      return this.fake.once(body, isHabit ? "habit.propose" : "rehearsal.start", body, 201, () => {
        if (isHabit) { const habit = { ...structuredClone(recorded.habit_proposed), ...body, id: this.fake.nextId("habit"), revision: 1, state: "proposed", checkins: [] } as Habit; this.habits.push(habit); return structuredClone(habit); }
        this.fake.personalThread ??= this.fake.addThread(this.fake.nextId("personal"), "Me", "mentor");
        const thread = this.fake.addThread(this.fake.personalThread.workspace_id, "Fictional conversation practice", "mentor");
        const rehearsal = { ...structuredClone(recorded.rehearsal), ...body, id: this.fake.nextId("rehearsal"), thread_id: thread.id, workspace_id: thread.workspace_id } as Rehearsal;
        this.rehearsals.push(rehearsal); return structuredClone(rehearsal);
      });
    }
    const value = isHabit ? this.habits.find(h => h.id === decodeURIComponent(path.split("/")[3])) : this.rehearsals.find(r => r.id === decodeURIComponent(path.split("/")[3]));
    if (!value) return fail("That saved practice is unavailable.", 404);
    if (method === "GET") return Response.json(value);
    const operation = path.endsWith("/feedback/cancel") ? "cancel_feedback" : path.split("/")[4]; const receipt = `${isHabit ? "habit" : "rehearsal"}.${operation}`;
    const replay = this.fake.replay(body, body, receipt); if (replay) return replay;
    if (body!.expected_revision !== value.revision) return fail("This saved practice changed. Reload it.", 409);
    return this.fake.once(body, receipt, body, operation === "check-ins" ? 201 : 200, () => {
      value.revision++;
      if (isHabit) { const habit = value as Habit; if (operation === "decision") habit.state = body!.decision === "accept" ? "active" : "dismissed"; else if (operation === "state") habit.state = String(body!.state); else if (operation === "check-ins") { const check = { ...structuredClone(recorded.habit_checkin), id: this.fake.nextId("checkin"), experiment_id: habit.id, outcome: String(body!.outcome), note: body!.note as string | null }; habit.checkins.push(check); return check; } }
      else { const rehearsal = value as Rehearsal; if (["feedback", "cancel_feedback"].includes(operation)) { rehearsal.debrief = { status: "unavailable", reason: "Optional AI feedback is unavailable in this authored preview. Use the real backend for budgeted feedback.", quote: null, observation: null, alternative: null, experiment: null }; return structuredClone(rehearsal); } rehearsal.state = operation === "finish" ? "finished" : body!.state as Rehearsal["state"]; if (operation === "finish") rehearsal.debrief = { status: "unavailable", reason: "This authored preview has no model feedback.", quote: null, observation: null, alternative: null, experiment: null }; }
      return structuredClone(value);
    });
  }
}
