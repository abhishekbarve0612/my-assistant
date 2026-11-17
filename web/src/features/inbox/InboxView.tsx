import { RoomHeading } from "../../ui/RoomHeading";
import { LettersInbox } from "../letters/LettersInbox";
import { letterUnread, LETTERS_CHANGED } from "../../api/letters";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, acceptProposal, dismissProposal, getProfile, listSuggestedActions, listWorkspaces, transitionAction } from "../../api/client";
import type { Action, Directness, InboxItem, Language, ProfileField, ProfileProposal } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { EmptyState, Loading, Notice, type NoticeState } from "../../ui/Notice";
import { DIRECTNESS, LANGUAGES } from "../me/Onboarding";
import { PreparedCards } from "./PreparedCards";
import { AuditInbox } from "../audit/AuditInbox";
import { listAudits, unreadAuditRuns } from '../../api/audit';
import { MemoryProposals } from "../memory/MemoryProposals";
import { RECORDS_CHANGED, listMemoryProposals } from "../../api/memoryProposals";

export const FIELD_LABEL: Record<ProfileField, string> = {
  work_hours: "Work hours",
  work_location: "Work location",
  routine: "Routine",
  weekly_availability: "Study time",
  goals: "Goals",
  directness: "Directness",
  language: "Language",
  motivators: "What motivates you",
  avoid_topics: "Topics to avoid",
};

const KIND_LABEL: Record<Action["kind"], string> = {
  suggestion: "Suggestion",
  commitment: "Commitment",
  open_question: "Open question",
  todo: "To-do",
};

interface Loaded { items: InboxItem[]; profileRevision: string }

async function loadInbox(): Promise<Loaded> {
  const [about, actions, workspaces] = await Promise.all([
    getProfile(),
    listSuggestedActions(),
    listWorkspaces(),
  ]);
  const titles = new Map(workspaces.map((w) => [w.id, w.title]));
  return {
    profileRevision: about.profile.revision,
    items: [
      ...about.proposals.map((proposal): InboxItem => ({ kind: "profile_proposal", id: `p:${proposal.id}`, proposal })),
      ...actions.map((action): InboxItem => ({ kind: "action", id: `a:${action.id}`, action, workspaceTitle: titles.get(action.workspace_id) ?? null })),
    ],
  };
}

/** The number of items waiting, for the navigation badge. */
export function useInboxCount() {
  const [letterCount, setLetterCount] = useState(0);
  useEffect(() => { let active = true; const update = () => { letterUnread().then(r => { if(active) setLetterCount(r.count); }).catch(() => {}); }; update(); const timer=setInterval(update,15000); window.addEventListener(LETTERS_CHANGED,update); return()=>{active=false;clearInterval(timer);window.removeEventListener(LETTERS_CHANGED,update)}; }, []);
  const [count, setCount] = useState(0);
  const generation = useRef(0);
  const refresh = useCallback(() => {
    const current = ++generation.current;
    Promise.all([loadInbox(), listMemoryProposals(),listAudits().then(data=>unreadAuditRuns(data.items).length).catch(()=>0)]).then(([loaded, memories, audits]) => {
      if (current === generation.current) setCount(loaded.items.length + memories.filter((p) => !p.personal).length+audits);
    }, () => {});
  }, []);
  useEffect(() => {
    const visible = () => { if (document.visibilityState === "visible") refresh(); };
    refresh(); window.addEventListener(RECORDS_CHANGED, refresh); document.addEventListener("visibilitychange", visible);
    return () => { generation.current++; window.removeEventListener(RECORDS_CHANGED, refresh); document.removeEventListener("visibilitychange", visible); };
  }, [refresh]);
  return { count: count + letterCount, letterCount, refresh };
}

/**
 * Everything the assistant filed for the owner: About me proposals and suggested actions. Each
 * can be accepted, corrected and accepted, or let go, with one action.
 */
export function InboxView({ onChange }: { onChange: () => void }) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [letterItems,setLetterItems]=useState(0);
  const [auditCount,setAuditCount]=useState<number|null>(null);

  const generation = useRef(0);
  const load = useCallback(async () => {
    const current = ++generation.current;
    setError(null);
    try { const next = await loadInbox(); if (current === generation.current) setLoaded(next); }
    catch (failure) { if (current === generation.current) setError(failure instanceof ApiError ? failure.message : "Couldn't load the inbox."); }
  }, []);
  useEffect(() => {
    const refresh = () => { void load(); };
    const visible = () => { if (document.visibilityState === "visible") refresh(); };
    refresh(); window.addEventListener(RECORDS_CHANGED, refresh); document.addEventListener("visibilitychange", visible);
    return () => { generation.current++; window.removeEventListener(RECORDS_CHANGED, refresh); document.removeEventListener("visibilitychange", visible); };
  }, [load]);

  const resolved = (id: string, profileRevision?: string) => {
    generation.current++;
    setLoaded((previous) => previous && {
      items: previous.items.filter((item) => item.id !== id),
      profileRevision: profileRevision ?? previous.profileRevision,
    });
    onChange();
  };

  return <section className="page">
    <RoomHeading room="today" title="Inbox" description="A few things to look over. You decide what happens next." />
    <LettersInbox onCountChange={setLetterItems} />
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    {!loaded && !error && <Loading />}
    {!error && loaded?.items.length === 0 && auditCount===0 && letterItems===0 && <EmptyState title="Nothing waiting">New suggestions from the assistant land here for you to accept, correct, or let go.</EmptyState>}
    {!!loaded?.items.length && <ul className="inbox-list">
      {loaded.items.map((item) => <li key={item.id}>
        {item.kind === "profile_proposal"
          ? <ProposalCard proposal={item.proposal} profileRevision={loaded.profileRevision} onResolved={(revision) => resolved(item.id, revision)} onStale={() => void load()} />
          : <ActionCard action={item.action} workspaceTitle={item.workspaceTitle} onResolved={() => resolved(item.id)} onStale={() => void load()} />}
      </li>)}
    </ul>}
    <PreparedCards />
    <AuditInbox onCountChange={setAuditCount}/>
    <MemoryProposals personal={false} />
  </section>;
}

function useCardAction(onStale: () => void) {
  const lock = useRef(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const run = async (name: string, work: () => Promise<void>) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(name); setNotice(null);
    try { await work(); }
    catch (error) {
      lock.current = false;
      setBusy(null);
      if (error instanceof ApiError && (error.code === "stale_revision" || error.code === "not_found" || error.code === "conflict")) {
        setNotice({ message: "This changed somewhere else. Showing the latest version.", action: { label: "Refresh", run: onStale } });
      } else {
        setNotice({ message: error instanceof ApiError ? error.message : "Couldn't save that. Try again." });
      }
    }
  };
  return { busy, notice, run };
}

export function ProposalCard({ proposal, profileRevision, onResolved, onStale }: { proposal: ProfileProposal; profileRevision: string; onResolved: (revision?: string) => void; onStale: () => void }) {
  const titleId = useId();
  const [correcting, setCorrecting] = useState(false);
  const [value, setValue] = useState<unknown>(proposal.value);
  const action = useCardAction(onStale);
  const label = FIELD_LABEL[proposal.field];

  const accept = (corrected?: unknown) => action.run("accept", async () => {
    const result = await acceptProposal(proposal.id, profileRevision, corrected);
    onResolved(result.profile.revision);
  });
  const submit = (event: FormEvent) => { event.preventDefault(); void accept(value); };

  return <article className="card inbox-card" aria-labelledby={titleId}>
    <p className="eyebrow">About me</p>
    <h2 id={titleId}><span className="sr-only">About me: </span>{label}</h2>
    {!correcting && <p className="proposal-value">{describeValue(proposal.value)}</p>}
    <p className="card-reason">{proposal.reason}</p>
    {correcting
      ? <form onSubmit={submit} className="correct-form"><fieldset className="correct-form" disabled={action.busy !== null}>
        <ValueEditor field={proposal.field} label={label} value={value} onChange={setValue} />
        <div className="card-actions">
          <Button type="submit" variant="primary" busy={action.busy === "accept"}>Save and accept</Button>
          <Button type="button" onClick={() => { setCorrecting(false); setValue(proposal.value); }}>Cancel</Button>
        </div>
      </fieldset></form>
      : <div className="card-actions">
        <Button type="button" variant="primary" busy={action.busy === "accept"} disabled={action.busy !== null} onClick={() => void accept()}>Accept</Button>
        <Button type="button" variant="outline" disabled={action.busy !== null} onClick={() => setCorrecting(true)}>Correct</Button>
        <Button type="button" busy={action.busy === "dismiss"} disabled={action.busy !== null}
          onClick={() => void action.run("dismiss", async () => { await dismissProposal(proposal.id); onResolved(); })}>Not now</Button>
      </div>}
    <Notice notice={action.notice} />
  </article>;
}

function ActionCard({ action: item, workspaceTitle, onResolved, onStale }: { action: Action; workspaceTitle: string | null; onResolved: () => void; onStale: () => void }) {
  const titleId = useId();
  const [correcting, setCorrecting] = useState(false);
  const [title, setTitle] = useState(item.title);
  const [minutes, setMinutes] = useState(String(item.minutes));
  const [finish, setFinish] = useState(item.finish_condition);
  const [submitted, setSubmitted] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const action = useCardAction(onStale);
  const minutesValid = Number.isInteger(Number(minutes)) && Number(minutes) >= 1 && Number(minutes) <= 720;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (action.busy !== null) return;
    setSubmitted(true);
    if (!title.trim() || !minutesValid) {
      requestAnimationFrame(() => form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
      return;
    }
    void action.run("accept", async () => {
      await transitionAction(item, "accepted", { title: title.trim(), minutes: Number(minutes), finish_condition: finish.trim() });
      onResolved();
    });
  };

  return <article className="card inbox-card" aria-labelledby={titleId}>
    <p className="eyebrow">{KIND_LABEL[item.kind]}{workspaceTitle ? ` · ${workspaceTitle}` : ""}{item.personal ? " · Personal" : ""}</p>
    <h2 id={titleId}>{item.title}</h2>
    <dl className="action-facts">
      <div><dt>Time</dt><dd>{item.minutes} min</dd></div>
      {item.finish_condition && <div><dt>Done when</dt><dd>{item.finish_condition}</dd></div>}
      {item.smaller_version && <div><dt>Smaller version</dt><dd>{item.smaller_version}</dd></div>}
    </dl>
    {item.reason && <p className="card-reason">Why: {item.reason}</p>}
    {correcting
      ? <form ref={form} noValidate onSubmit={submit} className="correct-form"><fieldset className="correct-form" disabled={action.busy !== null}>
        <Field label="Title" error={submitted && !title.trim() ? "Enter a title." : undefined}><input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label="Minutes" error={!minutesValid ? "Enter a whole number from 1 to 720." : undefined}><input type="number" min={1} max={720} step={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} /></Field>
        <Field label="Done when"><input value={finish} maxLength={300} onChange={(e) => setFinish(e.target.value)} /></Field>
        <div className="card-actions">
          <Button type="submit" variant="primary" busy={action.busy === "accept"}>Save and accept</Button>
          <Button type="button" onClick={() => setCorrecting(false)}>Cancel</Button>
        </div>
      </fieldset></form>
      : <div className="card-actions">
        <Button type="button" variant="primary" busy={action.busy === "accept"} disabled={action.busy !== null}
          onClick={() => void action.run("accept", async () => { await transitionAction(item, "accepted"); onResolved(); })}>Accept</Button>
        <Button type="button" variant="outline" disabled={action.busy !== null} onClick={() => setCorrecting(true)}>Correct</Button>
        <Button type="button" busy={action.busy === "drop"} disabled={action.busy !== null}
          onClick={() => void action.run("drop", async () => { await transitionAction(item, "dropped"); onResolved(); })}>Not now</Button>
      </div>}
    <Notice notice={action.notice} />
  </article>;
}

/** Edits one About me value in the shape its field uses. */
function ValueEditor({ field, label, value, onChange }: { field: ProfileField; label: string; value: unknown; onChange: (value: unknown) => void }) {
  if (field === "directness") return <ChoiceCards legend={label} name={`fix-${field}`} options={DIRECTNESS} value={value as Directness} onChange={onChange} />;
  if (field === "language") return <ChoiceCards legend={label} name={`fix-${field}`} options={LANGUAGES} value={value as Language} onChange={onChange} />;
  if (Array.isArray(value)) {
    return <label className="field"><span>{label}, one per line</span>
      <textarea rows={Math.max(2, value.length + 1)} defaultValue={value.join("\n")}
        onChange={(e) => onChange(e.target.value.split("\n").map((line) => line.trim()).filter(Boolean))} />
    </label>;
  }
  if (value && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    return <fieldset className="value-grid"><legend>{label}</legend>
      {entries.map(([key, part]) => part && typeof part === "object"
        ? Object.entries(part as Record<string, string>).map(([inner, text]) => <label key={`${key}.${inner}`} className="field"><span>{key} {inner}</span>
          <input value={text} onChange={(e) => onChange({ ...(value as object), [key]: { ...(part as object), [inner]: e.target.value } })} /></label>)
        : <label key={key} className="field"><span>{key}</span>
          <input type={typeof part === "number" ? "number" : "text"} value={String(part ?? "")}
            onChange={(e) => onChange({ ...(value as object), [key]: typeof part === "number" ? Number(e.target.value) : e.target.value })} /></label>)}
    </fieldset>;
  }
  return <label className="field"><span>{label}</span><input value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} /></label>;
}

function describeValue(value: unknown): string {
  if (Array.isArray(value)) return value.join(" · ");
  if (value && typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, part]) => `${key}: ${part && typeof part === "object" ? Object.values(part as object).join("–") : String(part)}`).join(", ");
  }
  return String(value);
}
