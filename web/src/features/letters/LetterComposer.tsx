import { useEffect, useRef, useState } from 'react';
import { ApiError, newRequestId } from '../../api/client';
import { rejectedMutation } from '../../api/errors';
import { getLetterDraft, saveLetterDraft, sendLetter, lettersChanged, type Letter, type LetterDraft } from '../../api/letters';
import { useStoredDraft } from '../../drafts';
import { Link } from '../../router';
import { Button } from '../../ui/Button';
interface Pending {body:string;request_id:string;draft_revision:number}
interface Draft {body:string;pending:Pending|null}
const valid=(v:unknown):v is Draft=>!!v&&typeof v==='object'&&'body' in v&&typeof v.body==='string'&&'pending' in v&&(v.pending===null||typeof v.pending==='object'&&v.pending!==null&&'request_id' in v.pending&&typeof v.pending.request_id==='string'&&'body' in v.pending&&typeof v.pending.body==='string'&&'draft_revision' in v.pending&&typeof v.pending.draft_revision==='number');
export function LetterComposer({letterId,disabled=false,onSent}:{letterId?:string;disabled?:boolean;onSent?:(letter:Letter)=>void}){
 const slot=letterId?`reply:${letterId}`:'scratchpad';
 const stored=useStoredDraft<Draft>(`letter:${slot}`,{body:'',pending:null},valid);
 const current=useRef(stored.value);current.current=stored.value;
 const [remote,setRemote]=useState<LetterDraft|null>(null);const [conflict,setConflict]=useState<LetterDraft|null>(null);
 const [status,setStatus]=useState('Loading draft…');const [error,setError]=useState('');const [sending,setSending]=useState(false);const [checkpointBusy,setCheckpointBusy]=useState(false);const [sent,setSent]=useState<string|null>(null);
 const busy=useRef(false);const alive=useRef(true);const saving=useRef(false);
 const update=(value:Draft)=>{current.current=value;stored.setValue(value)};
 useEffect(()=>{alive.current=true;let active=true;const start=current.current;
  getLetterDraft(slot).then(d=>{if(!active)return;setRemote(d);if(d.body&&d.body!==current.current.body){if(!start.body&&!start.pending&&current.current===start)update({body:d.body,pending:null});else setConflict(d);}setStatus('Draft recovered');}).catch(()=>{if(active){setStatus('Not saved to server (offline)');setError('Your writing stays on this device. Reconnect to check the saved draft.');}});
  return()=>{active=false;alive.current=false};
 },[slot]);
 useEffect(()=>{
  if(!remote||conflict||sending||stored.value.pending||stored.value.body===remote.body)return;
  const timer=setTimeout(async()=>{
   if(saving.current||busy.current)return;saving.current=true;setCheckpointBusy(true);setStatus('Saving…');const body=current.current.body;
   try{const d=await saveLetterDraft(slot,body,remote.revision);if(alive.current){setRemote(d);setStatus(current.current.body===body?'Saved':'Saving…');setError('');}}
   catch(e){if(alive.current){if(e instanceof ApiError&&e.code==='stale_revision'&&e.details.draft)setConflict(e.details.draft as LetterDraft);setStatus('Not saved to server');setError(e instanceof Error?e.message:'Could not save. Your words are still here.');}}
   finally{saving.current=false;if(alive.current)setCheckpointBusy(false);}
  },1000);return()=>clearTimeout(timer);
 },[stored.value,remote,conflict,sending,slot]);
 const submit=async()=>{
  if(busy.current||saving.current||disabled||conflict||!remote)return;
  const pending=current.current.pending??{body:current.current.body,request_id:newRequestId(),draft_revision:remote.revision};if(!pending.body.trim())return;
  busy.current=true;update({...current.current,pending});setSending(true);setError('');
  try{const letter=await sendLetter(pending.body,pending.request_id,pending.draft_revision,letterId);
   if(alive.current){const value=current.current;update({body:value.body===pending.body?'':value.body,pending:null});setSent(letter.id);setStatus('Letter sent');onSent?.(letter);
    try{const d=await getLetterDraft(slot);if(alive.current)setRemote(d);}catch{if(alive.current){setRemote(null);setError('Letter sent. Reopen this page to reconnect draft saving.');}}
   }lettersChanged();
  }catch(e){if(alive.current){if(rejectedMutation(e))update({...current.current,pending:null});setError(e instanceof Error?e.message:'Could not confirm sending. Check send to recover it.');}}
  finally{busy.current=false;if(alive.current)setSending(false);}
 };
 return <div className="letter-composer">
  {conflict&&<div role="alert" className="letter-conflict"><p>This draft changed elsewhere. Both versions are kept until you choose.</p><blockquote>{conflict.body}</blockquote><Button onClick={()=>{update({body:conflict.body,pending:null});setRemote(conflict);setConflict(null);setError('');}}>Keep the newer version</Button><Button onClick={()=>{setRemote(conflict);setConflict(null);setError('');}}>Keep mine</Button></div>}
  <label className="sr-only" htmlFor={`letter-${slot}`}>{letterId?'Your reply':'Your letter'}</label>
  <textarea id={`letter-${slot}`} value={stored.value.body} placeholder={letterId?'Write back, if you want to…':'Write whatever is on your mind…'} onChange={e=>{update({...current.current,body:e.target.value});setSent(null)}} onKeyDown={e=>{if((e.metaKey||e.ctrlKey)&&e.key==='Enter'&&!e.nativeEvent.isComposing){e.preventDefault();void submit()}}}/>
  <div className="letter-composer-footer"><small role="status">{stored.status==='unavailable'?'Device recovery unavailable. Copy your writing before leaving.':status}</small><Button variant="primary" busy={sending} disabled={disabled||checkpointBusy||!remote||!!conflict||(!stored.value.body.trim()&&!stored.value.pending)} onClick={()=>void submit()}>{stored.value.pending?'Check send':letterId?'Reply':'Send'}</Button></div>
  {error&&<p role="alert">{error}</p>}{(!remote||!!error)&&!stored.value.pending&&<Button onClick={()=>getLetterDraft(slot).then(d=>{setRemote(d);if(d.body&&d.body!==current.current.body&&d.revision!==remote?.revision)setConflict(d);setError('')}).catch(()=>setError('Still offline. Your writing is kept.'))}>Reconnect draft</Button>}
  {sent&&<p role="status">Letter sent · <Link to={`/letters/${sent}`}>View letter</Link></p>}
 </div>;
}
