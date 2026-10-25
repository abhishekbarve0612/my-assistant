import { ApiError } from '../../api/errors';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { getNote, listRecall, newRequestId } from '../../api/client';
import type { Job, Note, RecallItem } from '../../api/contracts';
import { cancelGuideJob, prepareGuide, readGuideJob, type GuideInput } from '../../api/materialWorkflows';
import { useStoredDraft } from '../../drafts';
import { useSearch } from '../../router';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Notice } from '../../ui/Notice';
import { MaterialRefLink } from '../sources/MaterialRefLink';
import { RecallCard } from '../today/RecallCard';
interface Draft extends GuideInput { requestId: string; submitted: boolean; jobId: string | null }
const valid = (v: unknown): v is Draft => !!v && typeof v === 'object' && 'prompt' in v && typeof v.prompt === 'string' && 'research' in v && typeof v.research === 'boolean' && 'no_rush' in v && typeof v.no_rush === 'boolean' && 'requestId' in v && typeof v.requestId === 'string' && 'submitted' in v && typeof v.submitted === 'boolean' && 'jobId' in v && (v.jobId === null || typeof v.jobId === 'string');
const active = (job: Job) => job.state === 'queued' || job.state === 'running';
export function StudyGuideForm({ workspaceId, noteId, onReady }: { workspaceId: string; noteId: string | null; onReady: () => void }) {
 const requestedRevision = new URLSearchParams(useSearch()).get('revision');
 const draft = useStoredDraft<Draft>(`guide-request:${workspaceId}`, { prompt: '', research: false, no_rush: false, requestId: newRequestId(), submitted: false, jobId: null }, valid);
 const [job, setJob] = useState<Job | null>(null); const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const [note, setNote] = useState<Note | null>(null);
 const [revisionError, setRevisionError] = useState(''); const [tick, setTick] = useState(0); const [recall, setRecall] = useState<RecallItem[]>([]); const [recallState, setRecallState] = useState('');
 const mutation = useRef(0); const writer = useRef<AbortController | null>(null); const ready = useRef(onReady); ready.current = onReady; const announced = useRef('');
 useEffect(() => { let live = true; setNote(null); setRevisionError(''); if (noteId) void getNote(noteId).then(n => { if (live && n.workspace_id === workspaceId && n.kind === 'study_guide') { const revision = requestedRevision ?? n.revision; if (n.revisions.some(r => r.id === revision)) setNote({ ...n, revision }); else setRevisionError('The requested guide revision is unavailable. Open an available version before revising.'); } }).catch(() => { if (live) setRevisionError('Could not read the selected guide revision. Creating a new guide still works.'); }); return () => { live = false; }; }, [noteId, workspaceId, requestedRevision]);
 useEffect(() => () => writer.current?.abort(), []);
 useEffect(() => { const refresh = () => { if (document.visibilityState === 'visible') setTick(v => v + 1); }; document.addEventListener('visibilitychange', refresh); return () => document.removeEventListener('visibilitychange', refresh); }, []);
 useEffect(() => {
  if (!draft.value.jobId) { setJob(null); return; }
  const generation = mutation.current; const c = new AbortController(); let timer: ReturnType<typeof setTimeout> | undefined; let reads = 0;
  const poll = async () => { try { const next = await readGuideJob(draft.value.jobId!, c.signal); if (c.signal.aborted || generation !== mutation.current) return; setJob(next); setError('');
   if (next.state === 'succeeded' && announced.current !== next.id) { announced.current = next.id; ready.current(); }
   if (active(next) && ++reads < 12) timer = setTimeout(() => void poll(), 5000);
  } catch { if (!c.signal.aborted) setError('Could not refresh the guide job. Its identity is saved; refresh status to check without generating again.'); } };
  void poll(); return () => { c.abort(); clearTimeout(timer); };
 }, [draft.value.jobId, tick]);
 const guideId = job?.state === 'succeeded' && typeof job.result?.note_id === 'string' ? job.result.note_id : null;
 const revision = typeof job?.result?.note_revision === 'string' ? job.result.note_revision : null;
 const recallJobId = typeof job?.result?.recall_job_id === 'string' ? job.result.recall_job_id : null;
 useEffect(() => { if (!guideId || !revision) { setRecall([]); setRecallState(''); return; } let live = true; let timer: ReturnType<typeof setTimeout> | undefined; let reads = 0;
 const read = async () => { try {
  const [items, recallJob] = await Promise.all([listRecall(workspaceId), recallJobId ? readGuideJob(recallJobId) : Promise.resolve(null)]);
  if (!live) return;
  setRecall(items.filter(item => item.origin.id === guideId && item.origin.revision === revision));
  setRecallState(recallJob && active(recallJob) ? 'Recall questions are being prepared from this guide.' : recallJob?.state === 'failed' ? 'Recall preparation failed. The guide is available.' : 'Recall proposals from this exact guide revision.');
  if (recallJob && active(recallJob) && ++reads < 12) timer = setTimeout(() => void read(), 5000);
 } catch { if (live) setRecallState('Could not read recall proposals. Refresh status to check again; the guide is available.'); } };
 void read(); return () => { live = false; clearTimeout(timer); };
 }, [guideId, revision, recallJobId, workspaceId, tick]);
 const edit = (patch: Partial<GuideInput>) => { if (!draft.value.submitted) draft.setValue({ ...draft.value, ...patch, requestId: newRequestId() }); };
 const submit = async (event: FormEvent) => { event.preventDefault(); if (writer.current || draft.value.submitted || !draft.value.prompt.trim()) return;
 const saved = { ...draft.value, submitted: true }; draft.setValue(saved); const c = new AbortController(); writer.current = c; setBusy(true); setError('');
 try { const next = await prepareGuide(workspaceId, saved, saved.requestId, c.signal); if (!c.signal.aborted) { draft.setValue({ ...saved, jobId: next.id }); setJob(next); } }
 catch (failure) { if (!c.signal.aborted) { if (failure instanceof ApiError && failure.status >= 400 && failure.status < 500 && (failure.code === 'stale_revision' || ![408, 409].includes(failure.status))) draft.setValue({ ...saved, submitted: false }); setError(failure instanceof Error ? failure.message : 'Could not confirm guide creation.'); } }
 finally { writer.current = null; if (!c.signal.aborted) setBusy(false); } };
 const reconcile = async () => { if (writer.current || !draft.value.submitted || draft.value.jobId) return; const c = new AbortController(); writer.current = c; setBusy(true);
 try { const next = await prepareGuide(workspaceId, draft.value, draft.value.requestId, c.signal); if (!c.signal.aborted) { draft.setValue({ ...draft.value, jobId: next.id }); setJob(next); setError(''); } } catch (failure) { if (!c.signal.aborted) setError(failure instanceof Error ? failure.message : 'Could not reconcile the request.'); } finally { writer.current = null; if (!c.signal.aborted) setBusy(false); } };
 const cancel = async () => { if (!job || writer.current) return; ++mutation.current; const c = new AbortController(); writer.current = c; setBusy(true); try { const result = await cancelGuideJob(job.id, newRequestId(), c.signal); if (!c.signal.aborted) setJob(result); } catch { if (!c.signal.aborted) setError('Cancellation is unconfirmed. Refresh status before taking another action.'); } finally { writer.current = null; if (!c.signal.aborted) setBusy(false); } };
 const locked = busy || draft.value.submitted;
 return <details className="material-disclosure" open={draft.value.submitted || undefined}><summary>Create or revise a study guide</summary>
 <Notice notice={error ? { message: error } : null} /><Notice notice={revisionError ? { message: revisionError } : null} />
 <form onSubmit={e => void submit(e)}><fieldset className="material-paste-fields" disabled={locked}><legend>Guide request</legend>
 <Field label="What should the guide explain?"><textarea rows={3} maxLength={2000} value={draft.value.prompt} onChange={e => edit({ prompt: e.target.value })} /></Field>
 {note && <label><input type="checkbox" checked={draft.value.note_id === note.id} onChange={e => edit({ note_id: e.target.checked ? note.id : undefined, input_revision: e.target.checked ? note.revision : undefined })} />Revise {note.title} from revision {note.revision}</label>}
 {draft.value.note_id && <p>Revising guide {draft.value.note_id} from the saved revision {draft.value.input_revision}.</p>}
 <label><input type="checkbox" checked={draft.value.research} onChange={e => edit({ research: e.target.checked })} />Include public web research</label>
 <label><input type="checkbox" checked={draft.value.no_rush} onChange={e => edit({ no_rush: e.target.checked })} />No rush: batch generation, usually ready within hours</label>
 <p className="muted">Uses paid model generation under your configured spending limits. Web research can add search charges. Multi-section guides may take minutes; no-rush requests can take hours.</p>
 <Button type="submit" variant="outline" disabled={!draft.value.prompt.trim()}>Request study guide</Button></fieldset></form>
 {draft.status === 'unavailable' && <p role="status">Local recovery is unavailable. Keep this page open until the job ID is confirmed.</p>}
 {draft.value.submitted && !draft.value.jobId && <div><p role="status">Request {draft.value.requestId} was sent; its job is not confirmed. Check the same request identity before creating another guide.</p><Button busy={busy} onClick={() => void reconcile()}>Check original guide request</Button></div>}
 {job && <section aria-label="Study guide job"><p role="status">Guide: {job.state === 'running' ? 'Writing' : job.state === 'needs_reconciliation' ? 'Needs reconciliation; refresh status before requesting again' : job.state}</p><small>Job {job.id}</small>
 {job.state === 'succeeded' && !guideId && <p role="status">This job finished without publishing a guide{typeof job.result?.skipped === 'string' ? `: ${job.result.skipped}` : ''}.</p>}
 {job.error?.message && <Notice notice={{ message: job.error.message }} />}
 <div className="form-actions"><Button disabled={busy} onClick={() => setTick(v => v + 1)}>Refresh guide status</Button>{active(job) && <Button busy={busy} onClick={() => void cancel()}>Cancel guide generation</Button>}</div>
 {guideId && <MaterialRefLink value={{ kind: 'study_guide', id: guideId, revision, title: 'Open guide', status: 'available' }} />}
 {guideId && <><p role="status">{recallState}</p>{recall.map(item => <RecallCard key={item.id} item={item} />)}</>}
 </section>}
 {(!draft.value.submitted || job && ['failed', 'cancelled', 'succeeded'].includes(job.state)) && <Button disabled={busy} onClick={() => { draft.clear(); setJob(null); setError(''); }}>Start a new guide request</Button>}
 </details>;
}
