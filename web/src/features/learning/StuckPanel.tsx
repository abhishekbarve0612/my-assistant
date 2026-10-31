import { useEffect, useRef, useState } from "react";
import { newRequestId } from "../../api/client";
import { rejectedMutation } from "../../api/errors";
import { changeStuck, startStuck, learningState, type StuckEpisode } from "../../api/learningActivities";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";

const labels: Record<string, string> = { clarify: "Clarify one word or step", prerequisite_check: "Check a prerequisite", new_example: "Try a different example", diagram: "Use a diagram", smaller_step: "Make the step smaller", pause: "Pause here" };
type Pending = { type: "start"; message: string; reason: string; request_id: string } | { type: "intervention" | "outcome"; value: string; episode: StuckEpisode; request_id: string };
interface Draft { message: string; reason: string; pending: Pending | null }
const valid = (v: unknown): v is Draft => !!v && typeof v === "object" && "message" in v && "reason" in v && "pending" in v;

export function StuckPanel({ threadId, episode, onChange }: { threadId: string; episode: StuckEpisode | null; onChange: (next: StuckEpisode) => void }) {
  const draft = useStoredDraft<Draft>(`stuck:${threadId}`, { message: "", reason: "", pending: null }, valid);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const send = async (pending: Pending) => {
    setBusy(true); setError(null); draft.setValue(p => ({ ...p, pending }));
    try {
      const next = pending.type === "start" ? await startStuck({ thread_id: threadId, message: pending.message, ...(pending.reason ? { reason: pending.reason } : {}), request_id: pending.request_id }) : await changeStuck(pending.episode, pending.type, pending.value, pending.request_id);
      if (live.current) { draft.setValue(p => ({ ...p, pending: null })); onChange(next); }
    } catch (failure) { if (live.current) {
      if (rejectedMutation(failure)) draft.setValue(p => ({ ...p, pending: null }));
      setError(failure instanceof Error ? failure.message : "Couldn't save this choice. Retry it before choosing another.");
    } }
    finally { if (live.current) setBusy(false); }
  };
  const change = (type: "intervention" | "outcome", value: string) => { if (episode) void send({ type, value, episode, request_id: newRequestId() }); };
  const locked = busy || !!draft.value.pending;
  return <section aria-label="Work through a stuck point">
    <h3>When something isn't clicking</h3>
    {episode?.state === "active" ? <>
      <p>{episode.message}</p><p className="callout">{episode.prompt}</p>
      {episode.return_step && <p className="muted">Your place in the lesson is saved: {episode.return_step.replaceAll("_", " ")}.</p>}
      {episode.needs_alternative && <p>Those approaches haven't helped yet. Try one prerequisite, a smaller step, or a pause.</p>}
      <div className="form-actions">{episode.intervention ? <><Button disabled={locked} onClick={() => change("outcome", "helped")}>That helped</Button><Button disabled={locked} onClick={() => change("outcome", "not_yet")}>Not yet</Button><Button disabled={locked} onClick={() => change("outcome", "paused")}>Pause here</Button></> : episode.interventions.map(value => <Button key={value} disabled={locked} onClick={() => change("intervention", value)}>{labels[value] ?? value}</Button>)}</div>
      <p className="muted">Use the conversation below to work through the chosen approach with your tutor.</p>
    </> : <form noValidate onSubmit={e => { e.preventDefault(); if (draft.value.message.trim() && !locked) void send({ type: "start", message: draft.value.message, reason: draft.value.reason, request_id: newRequestId() }); }}>
      {episode?.state === "paused" && <p>Your stopping point is saved. Start a new small step whenever you're ready.</p>}
      <Field label="Where did it stop making sense?"><textarea rows={2} maxLength={2000} value={draft.value.message} disabled={locked} onChange={e => draft.setValue(p => ({ ...p, message: e.target.value }))} /></Field>
      <Field label="What might help explain it?" hint="It's fine not to know. This is your description, not a judgment about you."><select value={draft.value.reason} disabled={locked} onChange={e => draft.setValue(p => ({ ...p, reason: e.target.value }))}><option value="">I'm not sure yet</option><option value="unclear_term">A word or step is unclear</option><option value="missing_prerequisite">I may be missing an earlier idea</option><option value="cannot_apply">I understand it but can't apply it</option><option value="too_large">There is too much at once</option><option value="hard_to_start">Getting started is difficult</option></select></Field>
      <Button type="submit" disabled={locked || !draft.value.message.trim()}>Find a smaller way in</Button>
    </form>}
    {error && <Notice notice={{ message: error, action: { label: "Reload saved help", run: () => {
      void learningState(threadId).then(next => { if (live.current && next.stuck) { onChange(next.stuck); setError(null); } }).catch(() => { if (live.current) setError("Couldn't reload. Your writing is kept here."); });
    } } }} />}
    {draft.value.pending && <Button busy={busy} disabled={busy} onClick={() => void send(draft.value.pending!)}>Retry saved choice</Button>}
  </section>;
}
