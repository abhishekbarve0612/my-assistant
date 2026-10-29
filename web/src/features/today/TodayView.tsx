import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import {
  ApiError, decideSuggestion, dueRecall, getBookmark, listActions, mentorSuggestions, openTodayPlan, savePlan, transitionAction,
} from "../../api/client";
import type { Action, Bookmark, DailyPlan, MentorSuggestion, RecallItem, Workspace } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { AskBox } from "./AskBox";
import { CatchUpCard } from "./CatchUpCard";
import { EveningSummaryCard } from "./EveningSummaryCard";
import { CommissionCard } from "./CommissionCard";
import { ReadinessTodayCard } from "./ReadinessTodayCard";
import { RecallCard } from "./RecallCard";
import { ResumeCard } from "./ResumeCard";
import { SessionCard } from "./SessionCard";
import { useOwnerTime } from "./useLocalDate";
import { ActiveProjectSession } from "../projects/ActiveProjectSession";
import { DsaRevisit } from "../dsa/DsaRevisit";
import { DeferredPanel } from "../../ui/DeferredPanel";
const loadDebriefToday = () => import("../debrief/DebriefToday");

/**
 * Today brings learning and personal items together: the catch-up card, where to resume, each
 * workspace's plan sized to the time available, suggestions waiting for a decision, and the
 * personal items that never appear inside a workspace.
 */
export function TodayView({ data }: { data: ShellData }) {
  const clock = useOwnerTime();
  const today = clock.today;
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  // Coming back to the page after a while reloads every section, catch-up card included.
  const [shown, setShown] = useState(0);
  useRefreshWhenShown(useCallback(() => setShown((n) => n + 1), []));
  const date = clock.timezone ? new Intl.DateTimeFormat(undefined, { timeZone: clock.timezone, weekday: "long", day: "numeric", month: "long" }).format(clock.now) : "Checking your date…";

  return <section className="page today">
    <header className="page-header"><p className="eyebrow">{date}</p><h1>Today</h1></header>
    <Notice notice={clock.error ? { message: clock.error, action: { label: "Retry timezone", run: clock.reload } } : null} />
    <AskBox workspaces={data.workspaces} />
    <SessionCard key={`session:${today}:${shown}`} />
    <ActiveProjectSession hideWhenEmpty />
    <ResumeSection key={`resume:${shown}`} workspaces={data.workspaces} />
    <CatchUpCard key={`catch-up:${shown}`} onChanged={refresh} />
    {data.workspaces?.map((workspace) => <WorkspaceDay key={`${workspace.id}:${today}:${version}:${shown}`} workspace={workspace} />)}
    {!!data.workspaces?.length && <SuggestedSection key={`suggested:${version}:${shown}`} workspaces={data.workspaces} />}
    <PersonalSection key={`${today}:${shown}`} />
    <EveningSummaryCard key={`evening:${today}:${shown}`} />
    <DeferredPanel name="daily debrief" load={loadDebriefToday}>{({ DebriefToday }) => <DebriefToday key={`debrief:${today}:${shown}`} onPlanChanged={refresh} />}</DeferredPanel>
    <ReadinessTodayCard key={`readiness:${shown}`} />
    {today && <DsaRevisit key={`dsa:${today}:${shown}`} />}
  </section>;
}

/** Reloads Today when the page comes back into view after a while, e.g. reopening the phone app,
 * so a change made on the laptop shows without a manual refresh. */
function useRefreshWhenShown(refresh: () => void, afterMs = 30_000) {
  useEffect(() => {
    let hiddenAt = 0;
    const changed = () => {
      if (document.visibilityState === "hidden") hiddenAt = Date.now();
      else if (hiddenAt && Date.now() - hiddenAt >= afterMs) refresh();
    };
    document.addEventListener("visibilitychange", changed);
    return () => document.removeEventListener("visibilitychange", changed);
  }, [refresh, afterMs]);
}

function ResumeSection({ workspaces }: { workspaces: Workspace[] | null }) {
  const [bookmarks, setBookmarks] = useState<Map<string, Bookmark> | null>(null);
  useEffect(() => {
    if (!workspaces) return;
    let live = true;
    Promise.all(workspaces.map((w) => getBookmark(w.id).catch(() => null))).then((found) => {
      if (live) setBookmarks(new Map(found.flatMap((b, i) => (b ? [[workspaces[i].id, b] as const] : []))));
    });
    return () => { live = false; };
  }, [workspaces]);

  return <section className="today-section" aria-labelledby="resume-heading">
    <h2 id="resume-heading">Pick up where you left off</h2>
    {(workspaces === null || (workspaces.length > 0 && bookmarks === null)) && <Loading />}
    {workspaces?.length === 0 && <EmptyState title="Nothing to resume yet"
      action={<Link className="button button-primary" to="/workspaces">Start a workspace</Link>}>
      Make a workspace for what you're learning, then ask your first question.
    </EmptyState>}
    {workspaces && bookmarks && workspaces.length > 0 && <ul className="card-list resume-list">
      {workspaces.map((workspace) => <li key={workspace.id}>
        {bookmarks.has(workspace.id)
          ? <ResumeCard workspace={workspace} bookmark={bookmarks.get(workspace.id)!} />
          : <Link className="card card-link" to={paths.workspace(workspace.id)}><Icon name="workspace" /><span>{workspace.title}</span></Link>}
      </li>)}
    </ul>}
  </section>;
}

/** One workspace's plan for today. Opening it again returns the same plan, so nothing doubles. */
function WorkspaceDay({ workspace }: { workspace: Workspace }) {
  const headingId = useId();
  const [plan, setPlan] = useState<DailyPlan | null>(null);
  const [actions, setActions] = useState<Map<string, Action>>(new Map());
  const [recall, setRecall] = useState<Map<string, RecallItem>>(new Map());
  const [recallError, setRecallError] = useState<string | null>(null);
  const [needsMinutes, setNeedsMinutes] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      const [opened, all, due] = await Promise.all([
        openTodayPlan(workspace.id).catch((failure) => {
          if (failure instanceof ApiError && failure.code === "invalid") return null;
          throw failure;
        }),
        listActions(workspace.id),
        dueRecall(workspace.id).then((items) => { setRecallError(null); return items; }).catch(() => {
          setRecallError("Couldn't load due recall. Your plan is still available."); return null;
        }),
      ]);
      setActions(new Map(all.map((a) => [a.id, a])));
      if (due) setRecall(new Map(due.map((r) => [r.id, r])));
      setPlan(opened);
      setNeedsMinutes(opened === null);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't open today's plan.");
    }
  }, [workspace.id]);
  useEffect(() => { void load(); }, [load]);

  const save = async (minutes: number, revision: string | null) => {
    const saved = await savePlan(workspace.id, minutes, revision).catch(async (failure) => {
      if (!(failure instanceof ApiError && failure.code === "stale_revision")) throw failure;
      const latest = await openTodayPlan(workspace.id);
      return savePlan(workspace.id, minutes, latest.revision);
    });
    setActions(new Map((await listActions(workspace.id)).map((a) => [a.id, a])));
    setPlan(saved);
    setNeedsMinutes(false);
    return saved;
  };

  const setMinutes = async (minutes: number) => {
    setError(null);
    try { await save(minutes, plan?.revision ?? null); setEditing(false); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't plan the day."); }
  };

  const update = (action: Action) => setActions((previous) => new Map(previous).set(action.id, action));

  // A smaller version is a change to the accepted plan, so it gets a new, visible plan revision.
  const shrunk = async (action: Action) => {
    if (!plan) return;
    try {
      await save(plan.available_minutes, plan.revision);
      setStatus(`Plan updated: “${action.title}” (${action.minutes} min) replaces the bigger version.`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "The task changed, but the plan couldn't be updated. Refresh to see it.");
    }
  };

  const planned = plan?.items ?? [];
  // Accepted after today's plan was made: opening Today keeps the plan as it was, so offer a re-plan.
  const waiting = [...actions.values()].filter((a) => !a.personal && a.kind !== "todo" && (a.state === "accepted" || a.state === "in_progress")
    && !a.planned_on && !planned.some((item) => item.action_id === a.id));
  const replan = async () => {
    if (!plan) return;
    setError(null);
    try {
      const saved = await save(plan.available_minutes, plan.revision);
      const added = saved.items.filter((item) => item.action_id && waiting.some((a) => a.id === item.action_id)).length;
      setStatus(added ? `Plan updated with ${added} new task${added === 1 ? "" : "s"}.` : "Nothing new fits today's time; it stays waiting.");
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't update the plan."); }
  };
  const missed = (plan?.missed ?? []).map((id) => actions.get(id)).filter((a): a is Action => !!a && (a.state === "accepted" || a.state === "in_progress"));

  return <section className="today-section workspace-day" aria-labelledby={headingId}>
    <div className="day-head">
      <h2 id={headingId}>{workspace.title}</h2>
      {plan && !editing && <p className="muted">{plan.available_minutes} minutes today · <button type="button" className="link-button" onClick={() => setEditing(true)}>Change</button></p>}
    </div>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    <Notice notice={recallError ? { message: recallError, action: { label: "Retry due recall", run: () => void load() } } : null} />
    {!plan && !needsMinutes && !error && <Loading />}
    {(needsMinutes || editing) && <MinutesForm initial={plan?.available_minutes} onSave={setMinutes} onCancel={editing ? () => setEditing(false) : undefined} />}
    {plan && <>
      {planned.length === 0
        ? <div className="day-empty">
          <p className="muted">{plan.available_minutes === 0 ? "Nothing is planned today, and that's fine." : "Nothing fits today's time yet. Accept a suggestion, or ask for one in a conversation."}</p>
          {plan.available_minutes > 0 && <Link className="button button-outline" to={paths.workspace(workspace.id)}>Open conversation</Link>}
        </div>
        : <ol className="plan-list" aria-label={`Plan for ${workspace.title}`}>
          {planned.map((item, index) => <li key={item.action_id ?? `review-${index}`} className={`plan-item slot-${item.slot}`}>
            <p className="slot-label">{item.slot === "primary" ? "Main task" : item.slot === "review" ? `Short review · ${item.minutes} min` : "If there's time"}</p>
            {item.action_id && actions.get(item.action_id) && <CommissionCard action={actions.get(item.action_id)!} onChange={update} onShrunk={shrunk} />}
            {item.slot === "review" && <div className="recall-stack">
              {item.recall_ids.map((id) => recall.get(id)).filter((r): r is RecallItem => !!r).map((r) => <RecallCard key={r.id} item={r} />)}
            </div>}
          </li>)}
        </ol>}
      {waiting.length > 0 && <p className="muted waiting">
        {waiting.length === 1 ? `“${waiting[0].title}” isn't` : `${waiting.length} accepted tasks aren't`} on today's plan yet.{" "}
        <button type="button" className="link-button" onClick={() => void replan()}>Fit into today</button>
      </p>}
      <p className="save-status" role="status">{status}</p>
      {missed.length > 0 && <div className="missed">
        <h3>From earlier days</h3>
        <p className="muted">These weren't finished. Make one smaller, move it, or drop it; they stay out of today's plan unless you choose.</p>
        <ul className="plan-list" aria-label={`Earlier work in ${workspace.title}`}>
          {missed.map((action) => <li key={action.id}><CommissionCard action={action} onChange={update} compact /></li>)}
        </ul>
      </div>}
    </>}
  </section>;
}

function MinutesForm({ initial, onSave, onCancel }: { initial?: number; onSave: (minutes: number) => Promise<void>; onCancel?: () => void }) {
  const id = useId();
  // Start from a real value, not a placeholder, so "Plan my day" works with one click.
  const [value, setValue] = useState(String(initial ?? 30));
  const [busy, setBusy] = useState(false);
  const minutes = Number(value);
  const valid = value.trim() !== "" && Number.isInteger(minutes) && minutes >= 0 && minutes <= 1440;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    try { await onSave(minutes); } finally { setBusy(false); }
  };
  return <form className="minutes-form" onSubmit={submit}>
    <p>How many minutes do you have today?</p>
    <div className="inline-form compact">
      <label htmlFor={id} className="sr-only">Minutes today</label>
      <input id={id} type="number" inputMode="numeric" min={0} max={1440} step={5} value={value} onChange={(e) => setValue(e.target.value)} />
      <Button type="submit" variant="primary" busy={busy} disabled={!valid}>Plan my day</Button>
      {onCancel && <Button type="button" onClick={onCancel}>Cancel</Button>}
    </div>
  </form>;
}

/** Learning work the assistant suggested. It is never shown as accepted until the owner says so. */
function SuggestedSection({ workspaces }: { workspaces: Workspace[] }) {
  const [items, setItems] = useState<Action[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listActions(undefined, "suggested").then((found) => setItems(found.filter((a) => !a.personal && !a.planned_on)), () => setItems([]));
  }, []);
  if (!items.length) return null;

  const decide = async (action: Action, state: "accepted" | "dropped") => {
    setBusy(action.id); setError(null);
    try {
      const next = await transitionAction(action, state);
      setItems((previous) => previous.map((a) => (a.id === next.id ? next : a)));
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(null); }
  };
  const title = (id: string) => workspaces.find((w) => w.id === id)?.title;

  return <section className="today-section" aria-labelledby="suggested-heading">
    <h2 id="suggested-heading">Suggested by the assistant</h2>
    <p className="muted">These aren't on your plan until you accept them.</p>
    <ul className="card-list single">
      {items.map((action) => <li key={action.id}>
        <article className="card suggestion" aria-label={action.title}>
          <div className="commission-head"><h3>{action.title}</h3>
            <span className="state-label state-suggested">{action.state === "suggested" ? "Suggested" : action.state === "accepted" ? "Accepted" : "Not now"}</span></div>
          <p className="eyebrow">{title(action.workspace_id)} · about {action.minutes} min</p>
          {action.reason && <p className="card-reason">{action.reason}</p>}
          {action.state === "suggested" && <div className="card-actions">
            <Button type="button" variant="primary" busy={busy === action.id} disabled={busy !== null} onClick={() => void decide(action, "accepted")}>Accept</Button>
            <Button type="button" disabled={busy !== null} onClick={() => void decide(action, "dropped")}>Not now</Button>
          </div>}
        </article>
      </li>)}
    </ul>
    {error && <p className="field-error" role="alert">{error}</p>}
  </section>;
}

/** Personal suggestions from the Me mentor and personal to-dos. They live here, not in workspaces. */
function PersonalSection() {
  const [suggestions, setSuggestions] = useState<MentorSuggestion[]>([]);
  const [todos, setTodos] = useState<Action[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    mentorSuggestions().then(setSuggestions, () => setSuggestions([]));
    listActions().then((all) => setTodos(all.filter((a) => a.personal && (a.state === "accepted" || a.state === "in_progress"))), () => setTodos([]));
  }, []);

  const decide = async (item: MentorSuggestion, decision: "accept" | "skip" | "done") => {
    setBusy(item.id); setError(null);
    try { const next = await decideSuggestion(item.id, decision); setSuggestions((previous) => previous.map((s) => (s.id === next.id ? next : s))); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(null); }
  };
  const finish = async (action: Action) => {
    setBusy(action.id); setError(null);
    try { const next = await transitionAction(action, "completed"); setTodos((previous) => previous.map((a) => (a.id === next.id ? next : a))); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(null); }
  };

  const open = suggestions.filter((s) => s.state !== "withdrawn");
  if (!open.length && !todos.length) return null;
  return <section className="today-section" aria-labelledby="personal-heading">
    <h2 id="personal-heading">For you</h2>
    <ul className="personal-list">
      {open.map((item) => <li key={item.id}>
        <div><strong>{item.text}</strong><small>{item.kind === "rest" ? "Rest" : `About ${item.minutes} min · or smaller: ${item.smaller_version}`}</small></div>
        {item.state === "suggested"
          ? <span className="card-actions">
            <Button type="button" variant="outline" disabled={busy !== null} onClick={() => void decide(item, "accept")}>Add to today</Button>
            <Button type="button" disabled={busy !== null} onClick={() => void decide(item, "done")}>Done</Button>
            <Button type="button" disabled={busy !== null} onClick={() => void decide(item, "skip")}>Skip</Button>
          </span>
          : <span className="state-label">{item.state === "accepted" ? "Added" : item.state === "done" ? "Done" : "Skipped"}</span>}
      </li>)}
      {todos.map((action) => <li key={action.id}>
        <div><strong>{action.title}</strong>{action.minutes > 0 && <small>About {action.minutes} min</small>}</div>
        {action.state === "completed"
          ? <span className="state-label">Done</span>
          : <span className="card-actions"><Button type="button" disabled={busy !== null} onClick={() => void finish(action)}>Done</Button></span>}
      </li>)}
    </ul>
    {error && <p className="field-error" role="alert">{error}</p>}
  </section>;
}
