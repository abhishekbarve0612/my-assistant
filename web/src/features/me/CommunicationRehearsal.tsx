import { useCallback, useEffect, useRef, useState } from "react";
import { newRequestId } from "../../api/client";
import type { Health, Thread } from "../../api/contracts";
import { companionCapabilities } from "../../api/learningActivities";
import { finishRehearsal, requestRehearsalFeedback, cancelRehearsalFeedback, getRehearsal, listRehearsals, startRehearsal, transitionRehearsal, mutationUncertain, type Rehearsal, type RehearsalInput } from "../../api/personalCoaching";
import { useStoredDraft } from "../../drafts";
import { Link, navigate } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { ConversationView } from "../conversation/ConversationView";

const initial: RehearsalInput = { situation: "", desired_behavior: "", counterpart_role: "", intensity: "gentle", support_mode: "listen" };
type Draft = { input: RehearsalInput; pending: { input: RehearsalInput; requestId: string } | null };
const valid = (v: unknown): v is Draft => !!v && typeof v === "object" && "input" in v && "pending" in v;

/** Optional entry point in Me; the actual exchange uses Talk's established composer. */
export function RehearsalLauncher() {
  const [enabled, setEnabled] = useState(false); const [items, setItems] = useState<Rehearsal[]>([]); const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);
  const draft = useStoredDraft<Draft>("rehearsal-setup", { input: initial, pending: null }, valid); const live = useRef(true);
  useEffect(() => { live.current = true; const abort = new AbortController(); void companionCapabilities(abort.signal).then(async caps => { if (!caps.personal || abort.signal.aborted) return; setEnabled(true); const found = await listRehearsals(abort.signal); if (!abort.signal.aborted) setItems(found.items); }).catch(() => { if (!abort.signal.aborted) setError("Couldn't open saved conversation practice."); }); return () => { live.current = false; abort.abort(); }; }, []);
  const send = async (pending: NonNullable<Draft["pending"]>) => { setBusy(true); setError(null); draft.setValue(p => ({ ...p, pending })); try { const item = await startRehearsal(pending.input, pending.requestId); if (live.current) { draft.clear(); navigate(`/talk?rehearsal=${encodeURIComponent(item.id)}`); } } catch (e) { if (live.current) { if (!mutationUncertain(e)) draft.setValue(p => ({ ...p, pending: null })); setError(e instanceof Error ? e.message : "Couldn't confirm this rehearsal. Your setup is kept here."); } } finally { if (live.current) setBusy(false); } };
  const locked = busy || !!draft.value.pending; const ready = [draft.value.input.situation, draft.value.input.desired_behavior, draft.value.input.counterpart_role].every(v => v.trim());
  if (!enabled) return null;
  return <section className="settings-section" aria-label="Communication practice"><h2>Practice a conversation</h2><p className="section-intro">Try your words with a fictional counterpart. This is practice, not a prediction of how someone will respond. Nothing is sent to another person.</p>
    {items.length > 0 && <details><summary>My saved rehearsals</summary><ul>{items.slice().reverse().map(item => <li key={item.id}><Link to={`/talk?rehearsal=${encodeURIComponent(item.id)}`}>{item.situation} · {item.state}</Link></li>)}</ul></details>}
    <details><summary>Set up a short rehearsal</summary><form noValidate onSubmit={e => { e.preventDefault(); if (ready && !locked) void send({ input: draft.value.input, requestId: newRequestId() }); }}>
      {([["situation", "What situation would I like to practice?"], ["desired_behavior", "What would I like to try doing?"], ["counterpart_role", "Who should the fictional counterpart play?"]] as const).map(([key, label]) => <Field key={key} label={label}><textarea rows={2} maxLength={1000} disabled={locked} value={draft.value.input[key]} onChange={e => draft.setValue(p => ({ ...p, input: { ...p.input, [key]: e.target.value } }))} /></Field>)}
      <Field label="Practice intensity"><select disabled={locked} value={draft.value.input.intensity} onChange={e => draft.setValue(p => ({ ...p, input: { ...p.input, intensity: e.target.value as RehearsalInput["intensity"] } }))}><option value="gentle">Gentle</option><option value="ordinary">Ordinary</option><option value="challenging">Challenging</option></select></Field>
      <Field label="What kind of support do I want?"><select disabled={locked} value={draft.value.input.support_mode} onChange={e => draft.setValue(p => ({ ...p, input: { ...p.input, support_mode: e.target.value as RehearsalInput["support_mode"] } }))}><option value="listen">Listen first</option><option value="perspective">Offer perspective</option><option value="plan">Help me plan</option></select></Field>
      <p className="muted">Up to six counterpart replies, with pause and stop at any time. AI replies use the same budget as Talk.</p><Button type="submit" variant="primary" disabled={locked || !ready}>Start fictional rehearsal</Button>
    </form></details>
    {error && <Notice notice={{ message: error }} />}{draft.value.pending && <Button busy={busy} onClick={() => void send(draft.value.pending!)}>Retry saved rehearsal setup</Button>}
  </section>;
}

type Pending = { type: "finish" | "active" | "paused" | "ended" | "continue" | "feedback" | "cancel_feedback"; revision: number; requestId: string };
const pendingValid = (v: unknown): v is { pending: Pending | null } => !!v && typeof v === "object" && "pending" in v;
export function CommunicationRehearsal({ id, providerMode }: { id: string; providerMode: Health["provider_mode"] }) {
  const [item, setItem] = useState<Rehearsal | null>(null); const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const saved = useStoredDraft(`rehearsal-control:${id}`, { pending: null as Pending | null }, pendingValid); const live = useRef(true);
  const load = useCallback(async () => { try { const next = await getRehearsal(id); if (live.current) { setItem(next); setError(null); } } catch (e) { if (live.current) setError(e instanceof Error ? e.message : "Couldn't open this rehearsal."); } }, [id]);
  useEffect(() => { live.current = true; void load(); return () => { live.current = false; }; }, [load]);
  useEffect(() => {
    if (item?.debrief?.status !== "pending") return;
    const timer = setInterval(() => void load(), 4000);
    return () => clearInterval(timer);
  }, [item?.debrief?.status, load]);
  const turnState = useCallback((_running: boolean) => { void load(); }, [load]);
  const change = async (pending: Pending) => { if (!item) return; setBusy(true); setError(null); saved.setValue({ pending }); const base = { ...item, revision: pending.revision };
    try { const next = pending.type === "continue" ? await startRehearsal({ situation: item.situation, desired_behavior: item.desired_behavior, counterpart_role: item.counterpart_role, intensity: item.intensity, support_mode: item.support_mode, continuation_of: item.id }, pending.requestId) : pending.type === "finish" ? await finishRehearsal(base, pending.requestId) : pending.type === "feedback" ? await requestRehearsalFeedback(base, pending.requestId) : pending.type === "cancel_feedback" ? await cancelRehearsalFeedback(base, pending.requestId) : await transitionRehearsal(base, pending.type, pending.requestId);
      if (live.current) { saved.clear(); if (pending.type === "continue") navigate(`/talk?rehearsal=${encodeURIComponent(next.id)}`); else setItem(next); }
    } catch (e) { if (live.current) { if (!mutationUncertain(e)) saved.clear(); setError(e instanceof Error ? e.message : "Couldn't confirm this choice. Your conversation remains saved."); } } finally { if (live.current) setBusy(false); }
  };
  const act = (type: Pending["type"]) => { void (async () => {
    setBusy(true); setError(null);
    try { const current = await getRehearsal(id); if (!live.current) return; setItem(current);
      if ((type === "ended" && current.state === "ended") || (type === "paused" && current.state === "paused") || (type === "finish" && current.state === "finished")) return;
      await change({ type, revision: current.revision, requestId: newRequestId() });
    } catch (e) { if (live.current) setError(e instanceof Error ? e.message : "Couldn't check the saved rehearsal. No new change was sent."); }
    finally { if (live.current) setBusy(false); }
  })(); };
  if (!item) return <section className="page"><Link to="/talk">Back to everyday Talk</Link>{error ? <Notice notice={{ message: error, action: { label: "Reload rehearsal", run: () => void load() } }} /> : <Loading label="Opening your saved rehearsal…" />}</section>;
  const thread: Thread = { id: item.thread_id, workspace_id: item.workspace_id, role: "mentor", title: "Fictional conversation practice", created_at: "" };
  const locked = busy || !!saved.value.pending;
  return <section className="workspace talk"><header className="workspace-header"><h1>Conversation practice</h1><p className="callout">Simulation · {item.counterpart_role} · {item.completed_turns} of 6 counterpart replies. Nothing in this scene becomes a real memory, reminder or commitment.</p><Link to="/talk">Back to everyday Talk</Link></header>
    {error && <Notice notice={{ message: error, action: { label: "Reload saved rehearsal", run: () => { void load(); } } }} />}
    <div className="form-actions">{item.state === "active" && <Button disabled={locked} onClick={() => act("paused")}>Pause rehearsal</Button>}{item.state === "paused" && <Button disabled={locked} onClick={() => act("active")}>Resume rehearsal</Button>}{["active", "paused", "debriefing"].includes(item.state) && <><Button disabled={locked} onClick={() => act("finish")}>Finish and look back</Button><Button disabled={locked} onClick={() => act("ended")}>End rehearsal now</Button></>}{["debriefing", "finished", "ended"].includes(item.state) && <Button disabled={locked} onClick={() => act("continue")}>Choose another six-reply segment</Button>}{saved.value.pending && <Button busy={busy} onClick={() => void change(saved.value.pending!)}>Retry saved rehearsal choice</Button>}</div>
    {item.debrief && <section className="callout" aria-label="Rehearsal look-back"><h2>Look back at your words</h2>{item.debrief.quote && <blockquote>{item.debrief.quote}</blockquote>}<p role="status">{item.debrief.reason}</p>{item.debrief.observation && <p>{item.debrief.observation}</p>}{item.support_mode !== "listen" && item.debrief.alternative && <p>{item.debrief.alternative}</p>}{item.support_mode !== "listen" && item.debrief.experiment && <p>Optional experiment: {item.debrief.experiment}</p>}</section>}
    {["finished", "ended"].includes(item.state) && <div className="form-actions">{item.debrief?.status === "pending" ? <Button disabled={locked} onClick={() => act("cancel_feedback")}>Cancel AI feedback</Button> : <><Button disabled={locked || item.turns?.length === 0} onClick={() => act("feedback")}>Request AI feedback on my words</Button><p className="muted">Optional feedback uses your configured AI budget. Your saved transcript remains available without it.</p></>}</div>}
    <div className="workspace-body view-conversation"><div className="conversation-area threads-hidden"><ConversationView key={thread.id} thread={thread} providerMode={providerMode} fixedRole="mentor" rehearsalRevision={item.revision} onTurnState={turnState} sendLocked={locked ? "A rehearsal change is waiting for confirmation." : undefined} closed={item.state !== "active" ? "This rehearsal is paused or finished. Your transcript is saved." : undefined} contextLabel="Fictional counterpart" /></div></div>
  </section>;
}
