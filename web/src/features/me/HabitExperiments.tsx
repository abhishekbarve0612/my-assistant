import { useCallback, useEffect, useRef, useState } from "react";
import { listGoals, newRequestId, request } from "../../api/client";
import { openPersonalSpace } from "../../api/mentor";
import { companionCapabilities } from "../../api/learningActivities";
import { checkHabit, decideHabit, listHabits, proposeHabit, transitionHabit, mutationUncertain, type Habit, type HabitInput } from "../../api/personalCoaching";
import type { Goal } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";

type Pending = { input: HabitInput; requestId: string };
const initial = { goal_id: "", title: "", cue: "", action: "", obstacle: "", smaller_action: "", review_on: null, support_mode: "listen" } as HabitInput;
const valid = (v: unknown): v is { input: HabitInput; remind: boolean; time: string; pending: Pending | null } => !!v && typeof v === "object" && "input" in v && "pending" in v;

export function HabitExperiments() {
  const [enabled, setEnabled] = useState(false); const [items, setItems] = useState<Habit[]>([]); const [goals, setGoals] = useState<Goal[]>([]); const [workspace, setWorkspace] = useState("");
  const [error, setError] = useState<string | null>(null); const [editing, setEditing] = useState<Habit | null>(null);
  const alive = useRef(true); useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const load = useCallback(async () => { try { const caps = await companionCapabilities(); if (!alive.current || !caps.personal) return false; setEnabled(true); const space = await openPersonalSpace(); const [found, personalGoals] = await Promise.all([listHabits(), listGoals(space.workspace_id)]); if (alive.current) { setWorkspace(space.workspace_id); setGoals(personalGoals.filter(g => g.personal && g.state === "active")); setItems(found.items); setEditing(previous => previous ? found.items.find(item => item.id === previous.id) ?? null : null); setError(null); return true; } return false; } catch { if (alive.current) setError("Couldn't open the saved habit experiments."); return false; } }, []);
  useEffect(() => { void load(); }, [load]);
  const replace = (habit: Habit) => { setItems(previous => previous.some(h => h.id === habit.id) ? previous.map(h => h.id === habit.id ? habit : h) : [...previous, habit]); };
  if (!enabled) return null;
  return <section className="settings-section" aria-label="Habit experiments"><h2>Small habit experiments</h2><p className="section-intro">Choose something small to try for a personal goal. Harder days create no debt, and listening can be enough.</p>
    {error && <Notice notice={{ message: error, action: { label: "Reload experiments", run: () => void load() } }} />}
    {items.map(item => <HabitCard key={item.id} habit={item} onChange={replace} onEdit={() => setEditing(item)} onReload={load} />)}
    <HabitForm key={editing ? `${editing.id}:${editing.revision}` : "new"} goals={goals} workspace={workspace} base={editing} onAdded={habit => { replace(habit); setEditing(null); }} onGoal={() => void load()} onCancel={() => setEditing(null)} onReload={load} />
  </section>;
}

export function HabitForm({ goals, workspace, base, onAdded, onGoal, onCancel, onReload }: { goals: Goal[]; workspace: string; base: Habit | null; onAdded: (habit: Habit) => void; onGoal: () => void; onCancel: () => void; onReload?: () => Promise<boolean> }) {
  const input: HabitInput = base ? { goal_id: base.goal_id, title: base.title, cue: base.cue, action: base.action, obstacle: base.obstacle, smaller_action: base.smaller_action, review_on: base.review_on, support_mode: base.support_mode, base_id: base.id, base_revision: base.revision } : initial;
  const draft = useStoredDraft(`habit-form:${base?.id ?? "new"}`, { input, remind: !!base?.reminder, time: base?.reminder?.at ?? "", pending: null as Pending | null }, valid);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const [goalText, setGoalText] = useState(""); const requestIds = useRef(new Map<string, string>()); const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const update = (key: keyof HabitInput, value: string | null) => draft.setValue(p => ({ ...p, input: { ...p.input, [key]: value } }));
  const save = async (pending: Pending) => { setBusy(true); setError(null); draft.setValue(p => ({ ...p, pending })); try { const next = await proposeHabit(pending.input, pending.requestId); if (alive.current) { draft.clear(); onAdded(next); } } catch (e) { if (alive.current) { if (!mutationUncertain(e)) draft.setValue(p => ({ ...p, pending: null })); setError(e instanceof Error ? e.message : "Couldn't confirm the proposal. Your draft is kept."); } } finally { if (alive.current) setBusy(false); } };
  const locked = busy || !!draft.value.pending;
  const staleBase = !!base && draft.value.input.base_revision !== base.revision;
  const ready = ["goal_id", "title", "cue", "action", "smaller_action"].every(k => String(draft.value.input[k as keyof HabitInput] ?? "").trim()) && (!draft.value.remind || !!draft.value.time || !!base?.reminder?.anchor);
  const addGoal = async () => { const text = goalText.trim(); if (!text) return; if (!requestIds.current.has(text)) requestIds.current.set(text, newRequestId()); setBusy(true); try { const goal = await request<Goal>("POST", `/workspaces/${encodeURIComponent(workspace)}/goals`, { title: text, personal: true, request_id: requestIds.current.get(text)! }); if (alive.current) { update("goal_id", goal.id); setGoalText(""); onGoal(); } } catch (e) { if (alive.current) setError(e instanceof Error ? e.message : "Couldn't save this goal."); } finally { if (alive.current) setBusy(false); } };
  return <details open={!!base}><summary>{base ? "Propose a change to this experiment" : "Set up a small experiment"}</summary>
    {!goals.length && <div><p>Experiments use a personal goal kept in Me.</p><Field label="A personal goal for this experiment"><input maxLength={200} value={goalText} disabled={busy} onChange={e => setGoalText(e.target.value)} /></Field><Button disabled={busy || !workspace || !goalText.trim()} onClick={() => void addGoal()}>Add goal in Me</Button></div>}
    {staleBase && <div className="callout"><p>This experiment changed. Current action: {base?.action}. Review the current experiment before applying your saved edits.</p><Button disabled={locked} onClick={() => draft.setValue(p => ({ ...p, input: { ...p.input, base_revision: base!.revision } }))}>Use current experiment as base</Button></div>}
    <form noValidate onSubmit={e => { e.preventDefault(); if (!ready || locked || staleBase) return; const payload = { ...draft.value.input, reminder: draft.value.remind ? (draft.value.time ? { at: draft.value.time, days: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] } : base?.reminder ?? null) : null }; void save({ input: payload, requestId: newRequestId() }); }}>
      <Field label="Personal goal kept in Me"><select disabled={locked || !!base} value={draft.value.input.goal_id} onChange={e => update("goal_id", e.target.value)}><option value="">Choose a personal goal</option>{goals.map(g => <option key={g.id} value={g.id}>{g.title}</option>)}</select></Field>
      {([ ["title", "Experiment name", 120], ["cue", "When will I try it?", 600], ["action", "The small action", 600], ["obstacle", "What might get in the way?", 600], ["smaller_action", "An even smaller version for harder days", 600] ] as const).map(([key, label, max]) => <Field key={key} label={label}><input disabled={locked} value={draft.value.input[key]} maxLength={max} onChange={e => update(key, e.target.value)} /></Field>)}
      <Field label="What support would help?"><select disabled={locked} value={draft.value.input.support_mode} onChange={e => update("support_mode", e.target.value)}><option value="listen">Listen first</option><option value="perspective">Offer perspective</option><option value="plan">Help me plan</option></select></Field>
      <Field label="Review on (optional)"><input type="date" disabled={locked} value={draft.value.input.review_on ?? ""} onChange={e => update("review_on", e.target.value || null)} /></Field>
      <label className="check-control"><input type="checkbox" disabled={locked} checked={draft.value.remind} onChange={e => draft.setValue(p => ({ ...p, remind: e.target.checked }))} />Remind me about this experiment</label>
      {draft.value.remind && base?.reminder?.anchor && <p className="muted">The existing reminder follows your {base.reminder.anchor} routine. Enter a time to replace that anchor, or leave it blank to keep it.</p>}
      {draft.value.remind && <Field label="Reminder time" hint="Your local time. Existing quiet hours, snooze and daily limits apply."><input type="time" disabled={locked} value={draft.value.time} onChange={e => draft.setValue(p => ({ ...p, time: e.target.value }))} /></Field>}
      <div className="form-actions"><Button type="submit" variant="primary" disabled={locked || !ready || staleBase}>Save experiment proposal</Button>{base && <Button disabled={busy} onClick={onCancel}>Cancel change</Button>}</div>
    </form>
    {error && <Notice notice={{ message: error, ...(base && onReload ? { action: { label: "Reload current experiment", run: () => { void onReload(); } } } : {}) }} />}{draft.value.pending && <Button busy={busy} onClick={() => void save(draft.value.pending!)}>Retry saved experiment proposal</Button>}
  </details>;
}

type HabitCommand = { operation: "decision" | "report" | "state"; value: string; note: string; revision: number; requestId: string };
const cardValid = (v: unknown): v is { note: string; pending: HabitCommand | null } => !!v && typeof v === "object" && "note" in v && "pending" in v;
export function HabitCard({ habit, onChange, onEdit, onReload }: { habit: Habit; onChange: (habit: Habit) => void; onEdit: () => void; onReload: () => Promise<unknown> }) {
  const draft = useStoredDraft(`habit-checkin:${habit.id}`, { note: "", pending: null as HabitCommand | null }, cardValid);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);
  const alive = useRef(true); useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const send = async (command: HabitCommand) => {
    setBusy(true); setError(null); draft.setValue(p => ({ ...p, pending: command }));
    const base = { ...habit, revision: command.revision };
    try {
      const next = command.operation === "decision" ? await decideHabit(base, command.value as "accept" | "dismiss", command.requestId) : command.operation === "report" ? await checkHabit(base, command.value, command.note, command.requestId) : await transitionHabit(base, command.value, command.requestId);
      if (alive.current) { onChange(next); draft.clear(); }
    } catch (e) { if (alive.current) { if (!mutationUncertain(e)) draft.setValue(p => ({ ...p, pending: null })); setError(e instanceof Error ? e.message : "Couldn't confirm this change."); } }
    finally { if (alive.current) setBusy(false); }
  };
  const act = (operation: HabitCommand["operation"], value: string) => void send({ operation, value, note: draft.value.note, revision: habit.revision, requestId: newRequestId() });
  const locked = busy || !!draft.value.pending; const resume = habit.state === "paused" || habit.support_state === "stopped";
  return <article className="card" aria-label={habit.title}><h3>{habit.title}</h3><p className="muted">{habit.state} · Your experiment</p><p>When: {habit.cue}</p><p>{habit.action}</p><p className="callout">Smaller version: {habit.smaller_action}</p><p>{habit.support_message}</p>
    {habit.state === "proposed" ? <div className="form-actions"><Button disabled={locked} onClick={() => act("decision", "accept")}>Try this experiment</Button><Button disabled={locked} onClick={() => act("decision", "dismiss")}>Dismiss experiment</Button></div> : ["active", "paused"].includes(habit.state) && <>
      {habit.state === "active" && <><Field label="A note about this attempt (optional)"><input maxLength={600} disabled={locked} value={draft.value.note} onChange={e => draft.setValue(p => ({ ...p, note: e.target.value }))} /></Field><div className="form-actions">{[["done", "I did it"], ["smaller", "I tried the smaller version"], ["skipped", "I skipped it"], ["blocked", "Something got in the way"]].map(([outcome, label]) => <Button disabled={locked} key={outcome} onClick={() => act("report", outcome)}>{label}</Button>)}</div></>}
      <div className="form-actions"><Button disabled={locked} onClick={() => act("state", resume ? "active" : "paused")}>{resume ? "Resume experiment" : "Pause experiment"}</Button><Button disabled={locked} onClick={onEdit}>Change experiment</Button><Button disabled={locked} onClick={() => act("state", "dropped")}>Let this experiment go</Button><Button disabled={locked} onClick={() => act("state", "completed")}>Finish experiment</Button></div>
    </>}
    <p className="muted">Check-ins are your reports, not a score. Missing a day adds nothing to tomorrow.</p>
    {habit.checkins.length > 0 && <details><summary>My check-in history</summary><ul>{habit.checkins.map(check => <li key={check.id}>{check.outcome}{check.note ? ` · ${check.note}` : ""}</li>)}</ul></details>}
    {error && <Notice notice={{ message: error, action: { label: "Reload experiments", run: () => { void onReload(); } } }} />}{draft.value.pending && <Button busy={busy} onClick={() => void send(draft.value.pending!)}>Retry saved experiment change</Button>}
  </article>;
}
