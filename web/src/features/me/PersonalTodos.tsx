import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { addPersonalTodo } from '../../api/mentor';
import { activityActions } from '../../api/activity';
import { getSettings, newRequestId } from '../../api/client';
import type { Action } from '../../api/contracts';
import { ActionCard } from '../activity/ActionCard';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Loading, Notice } from '../../ui/Notice';
import '../activity/activity.css';
export function PersonalTodos({workspaceId}:{workspaceId:string}){
 const [items,setItems]=useState<Action[]|null>(null);const [zone,setZone]=useState('');const [title,setTitle]=useState('');const [due,setDue]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [status,setStatus]=useState('');const requestId=useRef(newRequestId());
 const load=useCallback(async()=>{setError('');try{const [actions,settings]=await Promise.all([activityActions(workspaceId),getSettings()]);setItems(actions.filter(a=>a.kind==='todo'&&a.personal));setZone(settings.timezone);}catch(e){setError(e instanceof Error?e.message:'Could not load personal to-dos.');}},[workspaceId]);
 useEffect(()=>{void load();},[load]);
 const save=async(e:FormEvent)=>{e.preventDefault();if(busy||!title.trim())return;setBusy(true);setError('');try{const item=await addPersonalTodo(title,due||null,requestId.current);setItems(items=>[...(items??[]),item]);setTitle('');setDue('');requestId.current=newRequestId();setStatus('Personal to-do added.');}catch(e){setError(e instanceof Error?e.message:'Could not save. Your input is still here.');}finally{setBusy(false);}};
 return <section className="card personal-controls"><h2>Personal to-dos</h2><Notice notice={error?{message:error,action:{label:'Retry loading',run:()=>void load()}}:null}/>{items===null&&!error&&<Loading/>}{items&&<><p>Write a commitment for yourself. Due times use {zone}; accepted timed items can receive reminders.</p><form onSubmit={save}><Field label="Personal to-do"><input required maxLength={300} value={title} disabled={busy} onChange={e=>{setTitle(e.target.value);requestId.current=newRequestId();}}/></Field><Field label="Due time (optional)"><input type="datetime-local" value={due} disabled={busy} onChange={e=>{setDue(e.target.value);requestId.current=newRequestId();}}/></Field><Button type="submit" busy={busy} disabled={!title.trim()}>Add personal to-do</Button></form>{items.length===0&&<p>No personal to-dos yet.</p>}{items.map(action=><ActionCard key={action.id} action={action} onChange={updated=>setItems(items=>items?.map(item=>item.id===updated.id?updated:item)??[])} onRefresh={()=>void load()}/>)}<p role="status">{status}</p></> }</section>;
}
