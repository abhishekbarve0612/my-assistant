import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError, newRequestId } from '../../api/client';
import * as api from '../../api/audit';
import { useStoredDraft } from '../../drafts';
import { RECORDS_CHANGED } from '../../api/memoryProposals';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Loading, Notice } from '../../ui/Notice';
import './audit.css';

interface Pending { kind:'start'|'resume'; runId:string; body:api.AuditStart; requestId:string }
const validPending=(v:unknown):v is Pending|null => v===null || !!v && typeof v==='object' && 'kind' in v && (v.kind==='start'||v.kind==='resume') && 'requestId' in v && typeof v.requestId==='string' && 'runId' in v && typeof v.runId==='string' && 'body' in v && !!v.body && typeof v.body==='object';
const active=(run:api.AuditRun)=>run.state==='queued'||run.state==='running';
const runTitle:Record<api.AuditRun['state'],string>={queued:'Audit queued',running:'Audit in progress',paused:'Audit paused',completed:'Audit complete',cancelled:'Audit cancelled'};
const words=(value:string)=>value.replaceAll('_',' ');
const money=(value:number)=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:6}).format(value/1_000_000);
const pauseReason:Record<string,string>={
  provider_failed:'The model could not finish this batch. Saved progress is kept; resume when the model is available.',
  ready_to_retry:'The previous charge is settled, but this batch was not saved. Resuming explicitly makes another model call within your remaining allowance.',
  run_cap:'The audit allowance was reached. Completed batches are saved. Enter an additional allowance to continue.',
  budget_exceeded:'The session or daily spending limit was reached. Completed batches are saved.',
  budget_not_configured:'Set session and daily spending limits before using a paid model.',
  no_live_model:'Choose a live background model before reviewing conversations. Demo mode does not analyze feedback.',
  needs_reconciliation:'The previous call’s outcome needs review before another audit can run. It will not be sent again automatically.',
  invalid_output:'The model returned feedback that could not be verified. This batch was not marked reviewed.',
  stale_input:'A conversation changed during analysis. Start a new audit to review its current text.',
  coverage_gap:'Oversized exchanges remain unreviewed. Other batches were checked; these gaps did not advance coverage.',
  source_removed:'A source was removed during the audit. Its feedback has been cleared.',
};
function allowance(text:string):number|undefined {
  if(!text.trim()) return undefined;
  if(!/^(?:0|[1-9]\d{0,8})(?:\.\d{1,6})?$/.test(text)) return NaN;
  const [whole,fraction='']=text.split('.');
  const result=Number(whole)*1_000_000+Number(fraction.padEnd(6,'0'));
  return Number.isSafeInteger(result)&&result>0?result:NaN;
}

export function AuditPanel() {
  const [overview,setOverview]=useState<api.AuditOverview|null>(null);
  const [error,setError]=useState('');
  const [scope,setScope]=useState('');
  const [cap,setCap]=useState('');
  const [rescan,setRescan]=useState(false);
  const [selected,setSelected]=useState(()=>new URLSearchParams(window.location.search).get('audit')??'');
  const [resultScope,setResultScope]=useState('');
  const [busy,setBusy]=useState(false);
  const [status,setStatus]=useState('');
  const [fieldError,setFieldError]=useState('');
  const [dataVersion,setDataVersion]=useState(0);
  const pending=useStoredDraft<Pending|null>('feedback-audit-pending',null,validPending);
  const lock=useRef(false);
  const alive=useRef(true);
  const reader=useRef<AbortController|null>(null);
  const writer=useRef<AbortController|null>(null);
  const load=useCallback(async()=>{
    reader.current?.abort(); const controller=new AbortController(); reader.current=controller;
    try { const data=await api.listAudits(controller.signal); if(!controller.signal.aborted) {setOverview(data);setDataVersion(value=>value+1);setError('');} }
    catch(failure) {if(!controller.signal.aborted)setError(failure instanceof ApiError?failure.message:"Couldn't load conversation audits.");}
  },[]);
  useEffect(()=>{alive.current=true;void load();return()=>{alive.current=false;reader.current?.abort();writer.current?.abort();};},[load]);
  useEffect(()=>{const refresh=()=>void load();const visible=()=>{if(document.visibilityState==='visible')refresh();};window.addEventListener(RECORDS_CHANGED,refresh);document.addEventListener('visibilitychange',visible);return()=>{window.removeEventListener(RECORDS_CHANGED,refresh);document.removeEventListener('visibilitychange',visible);};},[load]);
  const running=overview?.items.some(active)??false;
  useEffect(()=>{if(!running)return;const timer=window.setInterval(()=>void load(),3000);return()=>clearInterval(timer);},[running,load]);
  const run=overview?.items.find(r=>r.id===selected)??overview?.items[0];
  const workspace=run?.scope.find(w=>w.id===resultScope)??run?.scope.find(w=>!w.personal)??run?.scope[0];
  const acceptRun=(saved:api.AuditRun)=>{
    setOverview(old=>old&&({...old,items:[saved,...old.items.filter(r=>r.id!==saved.id)]}));
    setSelected(saved.id);setResultScope('');
  };
  const perform=async(task:Pending)=>{
    if(lock.current)return;lock.current=true;setBusy(true);setError('');setStatus('');pending.setValue(task);
    const controller=new AbortController();writer.current=controller;
    try {
      const saved=task.kind==='start'?await api.startAudit(task.body,task.requestId,controller.signal):await api.resumeAudit(task.runId,task.body,task.requestId,controller.signal);
      if(!alive.current)return;pending.clear();acceptRun(saved);setStatus(saved.state==='completed'?saved.summary:'Audit queued. You can leave this page.');
    } catch(failure) {
      if(!alive.current)return;
      const definite=failure instanceof ApiError&&failure.status>=400&&failure.status<500&&failure.code!=='offline';
      if(definite)pending.clear();
      setError(definite?failure.message:'Could not confirm the audit request. Retry the same request to recover its saved result.');
    } finally {lock.current=false;writer.current=null;if(alive.current)setBusy(false);}
  };
  const submit=(event:FormEvent)=>{
    event.preventDefault();if(pending.value||running||busy)return;
    const amount=allowance(cap);
    if(Number.isNaN(amount)||(overview?.paid&&amount===undefined)) {setFieldError('Enter a positive USD allowance, with up to six decimal places.');return;}
    setFieldError('');
    void perform({kind:'start',runId:'',body:{...(scope?{workspace_ids:[scope]}:{}),...(amount!==undefined?{cap_microusd:amount}:{}),rescan},requestId:newRequestId()});
  };
  const resume=()=>{
    if(!run||pending.value)return;
    const amount=allowance(cap);
    if(Number.isNaN(amount)||(overview?.paid&&amount===undefined)){setFieldError('Enter a positive USD allowance, with up to six decimal places.');return;}
    setFieldError('');void perform({kind:'resume',runId:run.id,body:amount===undefined?{}:{cap_microusd:amount},requestId:newRequestId()});
  };
  const cancel=async()=>{
    if(!run||lock.current)return;lock.current=true;setBusy(true);setError('');
    try{const saved=await api.cancelAudit(run.id,newRequestId());if(alive.current)acceptRun(saved);}
    catch(failure){if(alive.current)setError(failure instanceof ApiError?failure.message:'Could not confirm cancellation. Reload saved audits before trying again.');}
    finally{lock.current=false;if(alive.current)setBusy(false);}
  };
  if(!overview)return error?<Notice notice={{message:error,action:{label:'Retry audits',run:()=>void load()}}}/>:<Loading label="Loading conversation audits…"/>;
  return <div className="audit-panel">
    <p>Review new conversation feedback when you choose. Progress is saved between runs; ordinary replies keep their current context window.</p>
    {overview.model&&<p className="muted">Next run uses {overview.model} · {overview.paid?'Paid model; your audit, session and daily limits apply.':'Free model; no paid model charge.'}</p>}
    <Notice notice={error?{message:error,action:{label:'Reload saved audits',run:()=>void load()}}:null}/>
    {pending.value&&<Notice tone="info" notice={{message:'An audit request is awaiting confirmation. Retrying uses the same request identity.'}}><Button disabled={busy} busy={busy} onClick={()=>pending.value&&void perform(pending.value)}>Retry same request</Button></Notice>}
    {!overview.model_ready&&<p className="callout">Configure a live background model to analyze feedback. Demo mode does not examine saved conversations. <a href="/settings#settings-models">Open model settings</a></p>}
    <form noValidate onSubmit={submit} className="correct-form">
      <fieldset className="correct-form" disabled={busy||running||!!pending.value}>
        <legend className="sr-only">Start a conversation audit</legend>
        <Field label="Conversations to review"><select value={scope} onChange={e=>setScope(e.target.value)}><option value="">All my workspaces, processed separately</option>{overview.workspaces.map(w=><option key={w.id} value={w.id}>{w.personal?'Me':w.title}</option>)}</select></Field>
        <Field label={run?.state==='paused'?'Additional audit allowance (USD)':'Audit allowance (USD)'} error={fieldError||undefined} hint={overview.paid?'Required for paid work. Session and daily limits also apply.':'Optional with a free model. No paid allowance is selected by default.'}><input inputMode="decimal" value={cap} onChange={e=>{setCap(e.target.value);setFieldError('');}} placeholder="For example, 0.25"/></Field>
        <label className="check-control"><input type="checkbox" checked={rescan} onChange={e=>setRescan(e.target.checked)}/> Recheck selected history</label>
        {rescan&&<p className="callout">This explicitly reprocesses older history and can cost more. Routine runs and auditor upgrades preserve previous progress.</p>}
        <Button type="submit" variant="primary" disabled={!overview.model_ready} busy={busy}>Run audit</Button>
      </fieldset>
    </form>
    <p role="status">{status}</p>
    {overview.items.length===0&&<p className="muted">No audits yet. Your first run can review the retained history in your chosen scope.</p>}
    {run&&<section aria-label="Audit progress" className="card">
      <h3>{runTitle[run.state]}</h3><p>{run.summary}</p>
      {run.total_units>0&&<progress aria-label="Reviewed batches" max={run.total_units} value={run.done_units} aria-valuetext={`${run.done_units} of ${run.total_units} batches reviewed`}/>}
      <p className="muted">{run.actual_microusd===null?`${money(run.charged_microusd)} reserved or charged; final usage is unknown.`:`Recorded cost: ${money(run.actual_microusd)}.`}</p>
      {run.reason&&<p className="callout">{pauseReason[run.reason]??`Paused: ${words(run.reason)}. Completed batches are saved.`}</p>}
      <div className="card-actions">
        {run.state==='paused'&&!['needs_reconciliation','coverage_gap','stale_input','source_removed'].includes(run.reason)&&<Button disabled={busy||!!pending.value||running||!overview.model_ready} onClick={resume}>Resume audit</Button>}
        {(active(run)||run.state==='paused')&&<Button disabled={busy||!!pending.value} onClick={()=>void cancel()}>Cancel audit</Button>}
        <Button disabled={busy} onClick={()=>void load()}>Refresh audit status</Button>
      </div>
      {run.scope.length>0&&<Field label="Results workspace"><select value={workspace?.id??''} onChange={e=>setResultScope(e.target.value)}>{run.scope.map(w=><option key={w.id} value={w.id}>{w.personal?'Me':w.title}</option>)}</select></Field>}
      {workspace&&<ScopedFindings key={`${run.id}:${workspace.id}`} run={run} workspace={workspace} dataVersion={dataVersion}/>}
    </section>}
    {overview.items.length>1&&<details><summary>Earlier audits</summary><ul className="plain-list">{overview.items.map(item=><li key={item.id}><Button onClick={()=>{setSelected(item.id);setResultScope('');}}>{new Date(item.created_at).toLocaleString()} · {words(item.state)}</Button></li>)}</ul></details>}
  </div>;
}

function ScopedFindings({run,workspace,dataVersion}:{run:api.AuditRun;workspace:api.AuditScope;dataVersion:number}) {
  const [items,setItems]=useState<api.AuditFinding[]|null>(null);
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [showDismissed,setShowDismissed]=useState(false);
  const visibleItems=items?.filter(item=>showDismissed||item.review_state!=='dismissed'||item.new_evidence);
  useEffect(()=>{const controller=new AbortController();setError('');void api.auditFindings(run.id,workspace.id,controller.signal).then(found=>{if(!controller.signal.aborted)setItems(found);}).catch(failure=>{if(!controller.signal.aborted){if(failure instanceof ApiError&&failure.code==='not_found')setItems([]);setError(failure instanceof ApiError?failure.message:'Could not load this workspace’s feedback.');}});return()=>controller.abort();},[run.id,workspace.id,run.done_units,run.state,refresh,dataVersion]);
  return <>
    <p className="muted">Saved feedback for {workspace.personal?'Me':workspace.title}. Personal instructions stay within this workspace.</p>
    <label className="check-control"><input type="checkbox" checked={showDismissed} onChange={event=>setShowDismissed(event.target.checked)}/> Show dismissed suggestions</label>
    <Notice notice={error?{message:error,action:{label:'Retry feedback',run:()=>setRefresh(n=>n+1)}}:null}/>
    {items===null&&!error&&<Loading label="Loading scoped feedback…"/>}
    {(['personal','app'] as const).map(bucket=><section key={bucket} aria-label={bucket==='personal'?'Personal instructions':'App improvements'}>
      <h4>{bucket==='personal'?'Personal instructions':'App improvements'}</h4>
      {visibleItems?.filter(item=>item.bucket===bucket).map(item=><FindingCard key={`${item.id}:${item.instruction}`} item={item} onReview={()=>setRefresh(n=>n+1)}/>)}
      {visibleItems&&!visibleItems.some(item=>item.bucket===bucket)&&<p className="muted">No saved {bucket==='personal'?'personal instructions':'app improvements'} in this workspace.</p>}
    </section>)}
  </>;
}

function FindingCard({item,onReview}:{item:api.AuditFinding;onReview:()=>void}) {
  const [instruction,setInstruction]=useState(item.instruction);
  const [status,setStatus]=useState('');
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const locked=useRef(false);
  const preferenceThread=item.preference_thread_id===undefined?item.thread_id:item.preference_thread_id;
  const copy=async()=>{try{await navigator.clipboard.writeText(instruction);setStatus(preferenceThread&&!item.personal_space?'Instruction copied. Paste it into workspace preferences and confirm it there.':'Instruction copied. A compatible preference editor is not available for this scope; nothing has been applied.');}catch{setError('Copy is unavailable. Select the instruction text and copy it manually.');}};
  const review=async(state:api.AuditFinding['review_state'])=>{
    if(locked.current)return;locked.current=true;setBusy(true);setError('');
    try{await api.reviewFinding(item.id,state,newRequestId());onReview();setStatus('Review saved. Accepted items are candidates for product planning.');}
    catch(failure){setError(failure instanceof ApiError?failure.message:'Could not confirm the review. Refresh feedback to check its saved state.');}
    finally{locked.current=false;setBusy(false);}
  };
  const destination=`/workspaces/${encodeURIComponent(item.workspace_id)}/threads/${encodeURIComponent(preferenceThread??'')}#explanation-preferences`;
  return <article className="inbox-card audit-finding">
    <h5>{item.title}</h5>
    <p className="eyebrow">{words(item.origin)} · {item.occurrences} feedback occurrence{item.occurrences===1?'':'s'} · {words(item.review_state)}</p>
    {item.new_evidence&&<p className="callout">New evidence has been added since your last review.</p>}
    {item.requested&&<p><strong>Requested:</strong> {item.requested}</p>}
    {item.observed&&<p><strong>Observed:</strong> {item.observed}</p>}
    <p className="muted">Recovery: {words(item.recovery)}. Diagnosis ({words(item.certainty)}): {item.diagnosis}</p>
    {item.bucket==='personal'&&<>
      <Field label="Suggested instruction" hint="Up to 200 characters. Editing or copying this does not change your preferences."><textarea rows={3} maxLength={200} value={instruction} onChange={e=>setInstruction(e.target.value)}/></Field>
      <div className="card-actions"><Button disabled={!instruction.trim()} onClick={()=>void copy()}>Copy instruction</Button>{!item.personal_space&&preferenceThread&&<a href={destination}>Open workspace preferences</a>}</div>
      <p className="muted">{item.personal_space||!preferenceThread?'A compatible custom instruction editor is not currently available for this scope. This suggestion has not been applied.':'Open Thread settings → How I explain things, paste the instruction, then confirm it. It applies to this workspace’s threads.'}</p>
    </>}
    <details><summary>Evidence</summary><ul className="plain-list">{item.evidence.map((ref,index)=><li key={`${ref.message_id}:${index}`}><blockquote>{ref.quote}</blockquote><a href={`/workspaces/${encodeURIComponent(item.workspace_id)}/threads/${encodeURIComponent(ref.thread_id)}`}>View cited conversation</a></li>)}</ul>{item.diagnostic_facts?.map(fact=><p key={fact.id} className="muted">Recorded {words(fact.type)}: {[fact.model,fact.outcome,fact.state].filter(Boolean).join(' · ')}</p>)}</details>
    <div className="card-actions">{item.bucket==='app'&&<><Button disabled={busy} onClick={()=>void review('accepted')}>Accept for planning</Button><Button disabled={busy} onClick={()=>void review('resolved')}>Mark resolved</Button></>}<Button disabled={busy||(item.review_state==='dismissed'&&!item.new_evidence)} onClick={()=>void review('dismissed')}>Dismiss suggestion</Button></div>
    <Notice notice={error?{message:error}:null}/><p role="status">{status}</p>
  </article>;
}
