import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, newRequestId } from '../../api/client';
import { listAudits, readAudit, unreadAuditRuns, type AuditRun } from '../../api/audit';
import { RECORDS_CHANGED, recordsChanged } from '../../api/memoryProposals';
import { Button } from '../../ui/Button';
import { Notice } from '../../ui/Notice';

/** Generic notifications only; workspace excerpts are read in the scoped audit view. */
export function AuditInbox({onCountChange}:{onCountChange?:(count:number|null)=>void}) {
  const [items,setItems]=useState<AuditRun[]|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState('');
  const generation=useRef(0);
  const operation=useRef(false);
  const mounted=useRef(true);
  const load=useCallback(async()=>{
    const current=++generation.current;
    try{const result=await listAudits();if(current===generation.current){setItems(unreadAuditRuns(result.items));setError('');}}
    catch(failure){if(current===generation.current)setError(failure instanceof ApiError?failure.message:'Could not load audit summaries.');}
  },[]);
  useEffect(()=>{mounted.current=true;const refresh=()=>void load();const visible=()=>{if(document.visibilityState==='visible')refresh();};refresh();window.addEventListener(RECORDS_CHANGED,refresh);document.addEventListener('visibilitychange',visible);return()=>{mounted.current=false;generation.current++;window.removeEventListener(RECORDS_CHANGED,refresh);document.removeEventListener('visibilitychange',visible);};},[load]);
  useEffect(()=>{onCountChange?.(items?.length??null);},[items,onCountChange]);
  const read=async(id:string)=>{
    if(operation.current)return;operation.current=true;setBusy(id);
    try{await readAudit(id,newRequestId());if(mounted.current){setItems(old=>old?.filter(run=>run.id!==id)??null);recordsChanged();}}
    catch(failure){if(mounted.current)setError(failure instanceof ApiError?failure.message:'Could not confirm this summary was read.');}
    finally{operation.current=false;if(mounted.current)setBusy('');}
  };
  if(!items?.length&&!error)return null;
  return <section aria-label="Conversation audit summaries"><h2>Conversation audits</h2>
    <Notice notice={error?{message:error,action:{label:'Retry audit summaries',run:()=>void load()}}:null}/>
    <ul className="inbox-list">{items?.map(run=><li key={run.id}><article className="card inbox-card">
      <p className="eyebrow">Conversation audit · {run.state}</p><h3>{run.state==='paused'?'Partial results saved':'Audit result available'}</h3>
      <p>{run.summary}</p><div className="card-actions"><a href={`/settings?audit=${encodeURIComponent(run.id)}#settings-conversation-audit`}>Open audit results</a><Button disabled={!!busy} busy={busy===run.id} onClick={()=>void read(run.id)}>Mark audit read</Button></div>
    </article></li>)}</ul>
  </section>;
}
