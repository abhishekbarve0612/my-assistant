import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { ApiError, addPractice, createGoal, listGoals, listPractices, reportWellbeing, setPracticePaused, transitionGoal } from "../../api/client";
import type { Goal, Practice, WellbeingSignal, Workspace } from "../../api/contracts";
import { Link, navigate } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { AboutMe, useProfile } from "./AboutMe";
import { Onboarding } from "./Onboarding";
import { ReminderSettingsSection, RoutineSettings } from "./RoutineSettings";
import { WeeklyCheckIn } from "./WeeklyCheckIn";
import { LookBacks } from "./LookBacks";
import { MemoryProposals } from "../memory/MemoryProposals";
import { HabitExperiments } from "./HabitExperiments";
import { RehearsalLauncher } from "./CommunicationRehearsal";

/**
 * Me: About me, personal goals and the small practices chosen for them, routine nudges and
 * reminders, reflections, and the weekly check-in. Personal items live here and in Today only.
 */
export function MeView({ data }: { data: ShellData }) {
  const [goalsVersion, setGoalsVersion] = useState(0);
  return <section className="page me">
    <header className="page-header"><h1>Me</h1><p>What the assistant knows about you, and the personal side of your days. It only changes when you change it or accept a proposal.</p></header>
    <nav className="section-nav" aria-label="Personal page sections">
      <a href="#about-heading">About me</a><a href="#personal-goals">Goals</a>
      <a href="#personal-reflections">Write</a><a href="#personal-routine">Routine settings</a>
    </nav>
    <AboutMe />
    <MemoryProposals personal />
    <PersonalGoals key={goalsVersion} workspaces={data.workspaces} />
    <HabitExperiments />
    <RehearsalLauncher />
    <Wellbeing />
    <WeeklyCheckIn onGoalsChanged={() => setGoalsVersion((v) => v + 1)} />
    <LookBacks />
    <div id="personal-reflections" className="anchor-section" tabIndex={-1} role="group" aria-label="Reflections"><h2>Write a letter</h2><p>Whoever fits will write back.</p><Link className="button button-outline" to="/write">Open Write</Link></div>
    <div id="personal-routine" className="me-routine-group anchor-section" tabIndex={-1} role="group" aria-label="Routine settings">
    <p className="me-group-title">Routine settings</p>
    <RoutineSettings />
    <ReminderSettingsSection />
    </div>
  </section>;
}

/** Re-running the onboarding questions from Me. */
export function AboutMeRoute() {
  const { about, error, load } = useProfile();
  if (error) return <section className="page"><Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} /></section>;
  if (!about) return <Loading />;
  return <Onboarding about={about} onDone={() => navigate("/me")} />;
}

const GOAL_STATE: Record<Goal["state"], string> = { active: "Active", paused: "Paused", achieved: "Achieved", dropped: "Let go" };

function PersonalGoals({ workspaces }: { workspaces: Workspace[] | null }) {
  const headingId = useId();
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [practices, setPractices] = useState<Practice[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!workspaces) return;
    setError(null);
    try {
      const [found, chosen] = await Promise.all([Promise.all(workspaces.map((w) => listGoals(w.id))), listPractices()]);
      setGoals(found.flat().filter((g) => g.personal && g.state !== "dropped"));
      setPractices(chosen);
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load personal goals."); }
  }, [workspaces]);
  useEffect(() => { void load(); }, [load]);

  const replaceGoal = (goal: Goal) => setGoals((previous) => previous?.map((g) => (g.id === goal.id ? goal : g)) ?? null);
  const replacePractice = (practice: Practice) => setPractices((previous) => previous.some((p) => p.id === practice.id) ? previous.map((p) => (p.id === practice.id ? practice : p)) : [...previous, practice]);

  return <section id="personal-goals" className="settings-section" tabIndex={-1} aria-labelledby={headingId}>
    <h2 id={headingId}>Personal goals</h2>
    <p className="section-intro">Goals for your own life, each with a small practice and a smaller version for harder days. Pause any of them any time.</p>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {!goals && !error && <Loading />}
    {goals?.length === 0 && <p className="muted">No personal goals yet.</p>}
    {goals?.map((goal) => <GoalCard key={goal.id} goal={goal} practices={practices.filter((p) => p.goal_id === goal.id)} onGoal={replaceGoal} onPractice={replacePractice} />)}
    {workspaces && workspaces.length > 0 && <AddGoal workspaces={workspaces} onAdded={(goal) => setGoals((previous) => [...(previous ?? []), goal])} />}
  </section>;
}

function GoalCard({ goal, practices, onGoal, onPractice }: { goal: Goal; practices: Practice[]; onGoal: (goal: Goal) => void; onPractice: (practice: Practice) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  const run = async (key: string, change: () => Promise<void>) => {
    setBusy(key); setError(null);
    try { await change(); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(null); }
  };
  const paused = goal.state === "paused";

  return <article className="card goal" aria-label={goal.title}>
    <div className="commission-head">
      <h3>{goal.title}</h3>
      <span className={`state-label state-${goal.state}`}>{GOAL_STATE[goal.state]}</span>
    </div>
    {(goal.state === "active" || paused) && <div className="card-actions">
      <Button type="button" variant="outline" busy={busy === "goal"} disabled={busy !== null}
        onClick={() => void run("goal", async () => onGoal(await transitionGoal(goal, paused ? "active" : "paused")))}>{paused ? "Resume goal" : "Pause goal"}</Button>
      {!paused && <Button type="button" disabled={busy !== null} onClick={() => void run("achieved", async () => onGoal(await transitionGoal(goal, "achieved")))}>Mark achieved</Button>}
    </div>}
    {practices.length > 0 && <ul className="practice-list">
      {practices.map((practice) => <li key={practice.id}>
        <article aria-label={practice.title}>
          <strong>{practice.title}</strong>
          <small>About {practice.minutes} min · smaller: {practice.smaller_version} ({practice.smaller_minutes} min){practice.state === "paused" ? " · Paused" : ""}</small>
          <Button type="button" busy={busy === practice.id} disabled={busy !== null}
            onClick={() => void run(practice.id, async () => onPractice(await setPracticePaused(practice.id, practice.state === "active")))}>
            {practice.state === "active" ? "Pause" : "Resume"}
          </Button>
        </article>
      </li>)}
    </ul>}
    {goal.state === "active" && (adding
      ? <AddPractice goal={goal} onAdded={(practice) => { onPractice(practice); setAdding(false); }} onCancel={() => setAdding(false)} />
      : <Button type="button" onClick={() => setAdding(true)}>Add a practice</Button>)}
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}

function AddPractice({ goal, onAdded, onCancel }: { goal: Goal; onAdded: (practice: Practice) => void; onCancel: () => void }) {
  const [title, setTitle] = useState("");
  const [minutes, setMinutes] = useState("15");
  const [smaller, setSmaller] = useState("");
  const [smallerMinutes, setSmallerMinutes] = useState("5");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const full = Number(minutes), small = Number(smallerMinutes);
  const valid = title.trim() && smaller.trim() && full >= 1 && full <= 120 && small >= 0 && small <= full;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!valid) return;
    setBusy(true); setError(null);
    try { onAdded(await addPractice({ goal_id: goal.id, title: title.trim(), minutes: full, smaller_version: smaller.trim(), smaller_minutes: small })); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't add the practice."); }
    finally { setBusy(false); }
  };
  return <form className="correct-form" onSubmit={submit}>
    <div className="field-row">
      <Field label="Practice"><input value={title} maxLength={200} placeholder="Walk 20 minutes" onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field label="Minutes"><input type="number" min={1} max={120} value={minutes} onChange={(e) => setMinutes(e.target.value)} /></Field>
    </div>
    <div className="field-row">
      <Field label="Smaller version" hint="For harder days."><input value={smaller} maxLength={200} placeholder="Walk to the corner and back" onChange={(e) => setSmaller(e.target.value)} /></Field>
      <Field label="Smaller minutes"><input type="number" min={0} max={120} value={smallerMinutes} onChange={(e) => setSmallerMinutes(e.target.value)} /></Field>
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
    <div className="card-actions">
      <Button type="submit" variant="primary" busy={busy} disabled={!valid}>Add practice</Button>
      <Button type="button" onClick={onCancel}>Cancel</Button>
    </div>
  </form>;
}

function AddGoal({ workspaces, onAdded }: { workspaces: Workspace[]; onAdded: (goal: Goal) => void }) {
  const [title, setTitle] = useState("");
  const [workspaceId, setWorkspaceId] = useState(workspaces[0].id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim()) return;
    setBusy(true); setError(null);
    try { onAdded(await createGoal(workspaceId, title.trim(), true)); setTitle(""); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't add the goal."); }
    finally { setBusy(false); }
  };
  return <form className="settings-form" onSubmit={submit}>
    <div className="field-row">
      <Field label="New personal goal"><input value={title} maxLength={200} placeholder="Sleep by 11" onChange={(e) => setTitle(e.target.value)} /></Field>
      {workspaces.length > 1 && <Field label="Kept with"><select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}>
        {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
      </select></Field>}
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
    <div className="form-actions"><Button type="submit" variant="outline" busy={busy} disabled={!title.trim()}>Add goal</Button></div>
  </form>;
}

const SIGNALS: { kind: WellbeingSignal; label: string; reply: string }[] = [
  { kind: "tired", label: "I'm tired", reply: "Noted. Suggestions will use the smaller version for now." },
  { kind: "pain", label: "I'm in pain", reply: "Noted. The next suggestion will be rest. Look after yourself." },
  { kind: "illness", label: "I'm unwell", reply: "Noted. The next suggestion will be rest. Get well soon." },
  { kind: "stop", label: "Stop suggesting for now", reply: "Done. No personal suggestions until you resume a practice." },
];

/** A quick word about how today feels; suggestions get smaller or stop. Nothing is owed later. */
function Wellbeing() {
  const headingId = useId();
  const [busy, setBusy] = useState<WellbeingSignal | null>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const send = async (signal: (typeof SIGNALS)[number]) => {
    setBusy(signal.kind); setError(null); setStatus("");
    try { await reportWellbeing(signal.kind); setStatus(signal.reply); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't send that."); }
    finally { setBusy(null); }
  };
  return <section className="settings-section" aria-labelledby={headingId}>
    <h2 id={headingId}>How today feels</h2>
    <p className="section-intro">Tell the mentor and today's personal suggestions adjust. A missed day never adds to tomorrow.</p>
    <div className="card-actions">
      {SIGNALS.map((signal) => <Button key={signal.kind} type="button" variant="outline" busy={busy === signal.kind} disabled={busy !== null} onClick={() => void send(signal)}>{signal.label}</Button>)}
    </div>
    <p className="save-status" role="status">{status}</p>
    {error && <p className="field-error" role="alert">{error}</p>}
  </section>;
}
