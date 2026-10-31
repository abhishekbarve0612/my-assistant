import { useCallback, useEffect, useRef, useState } from "react";
import { rejectedMutation } from "../../api/errors";
import { newRequestId } from "../../api/client";
import { activityCatalog, companionCapabilities, getAssistance, learningState, newActivity, type Activity, type Assistance, type CatalogItem, type LearningState } from "../../api/learningActivities";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";
import { ActivityPanel } from "./ActivityPanel";
import { StuckPanel } from "./StuckPanel";
import { VisualLearningPanel } from "./VisualLearningPanel";
import { FinishCheckpoint } from "./FinishCheckpoint";

export function LearningCompanionPanel(props: { threadId: string; workspaceId: string; refreshKey?: unknown; onLearnChange?: () => void }) {
  const [caps, setCaps] = useState({ learning: false, visual: false });
  useEffect(() => { const abort = new AbortController(); setCaps({ learning: false, visual: false }); void companionCapabilities(abort.signal).then(next => { if (!abort.signal.aborted) setCaps(next); }).catch(() => {}); return () => abort.abort(); }, [props.threadId]);
  return caps.learning ? <Companion key={props.threadId} {...props} visual={caps.visual} /> : null;
}
type Create = Parameters<typeof newActivity>[0];
const valid = (v: unknown): v is { pending: Create | null } => !!v && typeof v === "object" && "pending" in v;
function Companion({ threadId, workspaceId, refreshKey, visual, onLearnChange }: { threadId: string; workspaceId: string; refreshKey?: unknown; visual: boolean; onLearnChange?: () => void }) {
  const panel = useRef<HTMLDetailsElement>(null);
  const suggestionVersion = useRef(0);
  const [state, setState] = useState<LearningState | null>(null); const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [suggestion, setSuggestion] = useState<Assistance | null>(null); const [selected, setSelected] = useState("");
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false); const live = useRef(true);
  const draft = useStoredDraft(`activity-request:${threadId}`, { pending: null } as { pending: Create | null }, valid);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const refreshSuggestion = useCallback(async (topic?: string | null, signal?: AbortSignal) => {
    const version = ++suggestionVersion.current;
    if (!topic) { setSuggestion(null); return; }
    try { const next = await getAssistance(topic, signal); if (live.current && !signal?.aborted && version === suggestionVersion.current) setSuggestion(next); }
    catch { if (live.current && !signal?.aborted && version === suggestionVersion.current) setSuggestion(null); }
  }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    try { const [next, starters] = await Promise.all([learningState(threadId, signal), activityCatalog(signal)]); if (!live.current || signal?.aborted) return; setState(next); setCatalog(starters.items); setError(null);
      const topic = next.activity?.topic_id ?? next.learn?.node_id;
      await refreshSuggestion(topic, signal);
    } catch { if (live.current && !signal?.aborted) setError("Couldn't load the saved learning tools. You can keep chatting."); }
  }, [threadId, refreshSuggestion]);
  useEffect(() => { const abort = new AbortController(); void load(abort.signal); return () => abort.abort(); }, [load, refreshKey]);
  const changed = useCallback((activity: Activity) => {
    setState(previous => previous ? { ...previous, activity } : previous);
    void refreshSuggestion(activity.topic_id ?? state?.learn?.node_id);
  }, [refreshSuggestion, state?.learn?.node_id]);
  const create = async (body: Create) => { setBusy(true); setError(null); draft.setValue({ pending: body }); try { const activity = await newActivity(body); if (live.current) { changed(activity); draft.clear(); } } catch (failure) { if (live.current) { if (rejectedMutation(failure)) draft.clear(); setError(failure instanceof Error ? failure.message : "Couldn't confirm this activity. Retry the saved request."); } } finally { if (live.current) setBusy(false); } };
  const missionOwnsActivity = !!state?.activity && (state.mission?.checkpoint?.kind === "activity" && state.mission.checkpoint.activity.id === state.activity.id || state.mission?.history.some(step => step.activity_run_id === state.activity!.id));
  const prepare = (item?: CatalogItem) => void create({ workspace_id: workspaceId, thread_id: threadId, ...(state?.learn?.node_id ? { topic_id: state.learn.node_id } : {}), kind: item?.kind ?? "teach_back", ...(item ? { fixture_id: item.id } : {}), request_id: newRequestId() });
  return <details ref={panel} className="learning-companion"><summary>Practice &amp; learning help{state?.activity && <span className="muted"> · {state.activity.state === "submitted" ? "answer saved" : "activity saved"}</span>}</summary><div className="learning-companion-body">
    <p className="muted">Optional small attempts and different ways to understand. Your conversation remains yours to steer.</p>
    {error && <Notice notice={{ message: error, action: { label: "Reload learning tools", run: () => void load() } }} />}
    {!state && !error && <Loading label="Opening learning tools…" />}
    {state && <>
      <StuckPanel key={`stuck:${threadId}`} threadId={threadId} episode={state.stuck} onChange={stuck => setState(p => p ? { ...p, stuck } : p)} />
      {suggestion && <div className="callout"><p>{suggestion.reason}</p>{suggestion.reviewed_variant && <Button disabled={busy || !!draft.value.pending} onClick={() => prepare(suggestion.reviewed_variant!)}>Try the suggested task</Button>}</div>}
      {state.activity && !missionOwnsActivity && <ActivityPanel key={state.activity.id} run={state.activity} onChange={changed} />}
      {state.activity && !missionOwnsActivity && state.learn && <FinishCheckpoint key={`${state.learn.id}:${state.learn.checkpoint_id}`} run={state.activity} session={state.learn} onFinished={learn => { setState(p => p ? { ...p, learn } : p); onLearnChange?.(); }} />}
      {visual && <VisualLearningPanel key={`visual:${threadId}`} threadId={threadId} workspaceId={workspaceId} board={state.board} mission={state.mission} onBoard={board => setState(p => p ? { ...p, board } : p)} onMission={mission => setState(p => p ? { ...p, mission } : p)} onReturn={() => { if (panel.current) panel.current.open = false; document.getElementById(`message-${threadId}`)?.focus(); }} />}
      <section aria-label="Choose a new activity"><h3>Try something small</h3>
        <Field label="Authored starter"><select value={selected} disabled={busy || !!draft.value.pending} onChange={e => setSelected(e.target.value)}><option value="">Choose a starter</option>{catalog.map(item => <option key={item.id} value={item.id}>{item.kind.replaceAll("_", " ")} · {item.prompt}</option>)}</select></Field>
        <div className="form-actions"><Button disabled={!selected || busy || !!draft.value.pending} onClick={() => prepare(catalog.find(i => i.id === selected))}>Open starter</Button><Button disabled={busy || !!draft.value.pending} onClick={() => prepare()}>Explain the current idea in my words</Button></div>
        <p className="muted">Authored starters open without AI generation. Practice for your current idea may use your configured AI budget; without it, self-review is available.</p>
        {draft.value.pending && <Button busy={busy} onClick={() => void create(draft.value.pending!)}>Retry saved activity request</Button>}
      </section>
    </>}
  </div></details>;
}
