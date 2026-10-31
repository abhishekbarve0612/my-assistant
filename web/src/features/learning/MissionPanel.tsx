import { useCallback, useEffect, useRef, useState } from "react";
import { rejectedMutation } from "../../api/errors";
import { ApiError, newRequestId } from "../../api/client";
import { actOnMission, getMission, type Mission, type MissionAction } from "../../api/learningMissions";
import type { Activity } from "../../api/learningActivities";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { ActivityPanel } from "./ActivityPanel";

type Command = Parameters<typeof actOnMission>[1];
const valid = (v: unknown): v is { pending: Command | null } => !!v && typeof v === "object" && "pending" in v;
export function MissionPanel({ mission, onChange, onReturn }: { mission: Mission; onChange: (next: Mission) => void; onReturn?: () => void }) {
  const draft = useStoredDraft(`mission:${mission.id}`, { pending: null as Command | null }, valid);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const [conflict, setConflict] = useState(false);
  const live = useRef(true); useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const send = async (command: Command) => { setBusy(true); setError(null); draft.setValue({ pending: command }); try { const next = await actOnMission(mission.id, command); if (live.current) { onChange(next); draft.clear(); } } catch (e) { if (live.current) { if (rejectedMutation(e)) draft.clear(); setConflict(e instanceof ApiError && ["stale_revision", "conflict", "revision_conflict"].includes(e.code)); setError(e instanceof Error ? e.message : "Couldn't confirm this choice. Your mission stays saved."); } } finally { if (live.current) setBusy(false); } };
  const act = (action: MissionAction) => void send({ action, expected_revision: mission.revision, request_id: newRequestId() });
  const reload = async () => { setBusy(true); try { const next = await getMission(mission.id); if (live.current) { onChange(next); draft.clear(); setError(null); setConflict(false); } } catch { if (live.current) setError("Couldn't reload this mission. Your saved work remains available."); } finally { if (live.current) setBusy(false); } };
  const activityChanged = useCallback((activity: Activity) => { if (mission.checkpoint?.kind === "activity") onChange({ ...mission, checkpoint: { ...mission.checkpoint, activity } }); }, [mission, onChange]);
  const locked = busy || !!draft.value.pending; const checkpoint = mission.checkpoint;
  if (mission.unavailable) return <Notice notice={{ message: "This mission's supporting material was removed. Your other learning work is still available." }} />;
  return <section className="companion-activity" aria-label="Learning mission" aria-busy={busy}>
    <p className="eyebrow">Fictional learning mission · {mission.state === "completed" ? "path completed" : `Checkpoint ${mission.checkpoint_index + 1} of ${mission.checkpoint_count}`}</p><h3>{mission.title}</h3>
    <p className="muted">Consequences describe this teaching scenario. They do not predict a real system's performance or prove general mastery.</p>
    {mission.flawed_answer_exercise && <p className="callout">This is a deliberately flawed explanation exercise. Check its claims rather than taking them as facts.</p>}
    {mission.history.length > 0 && <details open><summary>My path so far</summary><ol>{mission.history.map(step => <li key={step.checkpoint_id}>{step.choice_text && <strong>{step.choice_text}: </strong>}{step.consequence}</li>)}</ol></details>}
    {mission.state === "active" && checkpoint && <section aria-label="Current mission checkpoint"><h4>{checkpoint.title}</h4><p>{checkpoint.situation}</p>
      {checkpoint.kind === "choice" ? <div className="form-actions">{checkpoint.choices.map(choice => <Button key={choice.id} disabled={locked} onClick={() => act({ type: "choose", choice_id: choice.id })}>{choice.text}</Button>)}</div> : <><ActivityPanel key={checkpoint.activity.id} run={checkpoint.activity} onChange={activityChanged} />{checkpoint.activity.state === "submitted" && checkpoint.activity.feedback && <Button variant="primary" disabled={locked} onClick={() => act({ type: "submit_activity", checkpoint_id: checkpoint.id, activity_run_id: checkpoint.activity.id })}>Continue from my saved answer</Button>}</>}
    </section>}
    {mission.debrief && <div className="callout"><h4>What happened on this path</h4><p>{mission.debrief.text}</p>{mission.debrief.supported_gap && <p>{mission.debrief.supported_gap}</p>}<p className="muted">{mission.debrief.limitations}</p></div>}
    <div className="form-actions">{mission.state === "active" && <Button disabled={locked} onClick={() => act({ type: "pause" })}>Pause mission</Button>}{mission.state === "paused" && <Button disabled={locked} onClick={() => act({ type: "resume" })}>Resume mission</Button>}{["active", "paused"].includes(mission.state) && <Button disabled={locked} onClick={() => act({ type: "end" })}>End this mission</Button>}{onReturn && <Button onClick={onReturn}>Keep my place and return to chat</Button>}</div>
    {error && <Notice notice={{ message: error, ...(conflict ? { action: { label: "Reload saved mission", run: () => void reload() } } : {}) }} />}{draft.value.pending && !conflict && <Button busy={busy} onClick={() => void send(draft.value.pending!)}>Retry saved mission choice</Button>}
  </section>;
}
