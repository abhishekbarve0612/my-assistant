import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import * as api from '../../api/mentor';
import { newRequestId } from '../../api/client';
import type { PersonalGoal, Practice, Reflection, RoutineItem, Suggestion } from '../../api/mentorTypes';
import { useStoredDraft } from '../../drafts';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Loading, Notice } from '../../ui/Notice';
import './mentor.css';
const initialReflection = {message:'',next:''};
const validReflection = (value:unknown):value is typeof initialReflection => !!value && typeof value === 'object' && 'message' in value && typeof value.message === 'string' && 'next' in value && typeof value.next === 'string';

export function PersonalControls({workspaceId}:{workspaceId:string}) {
  const [data,setData]=useState<{goals:PersonalGoal[];practices:Practice[];suggestions:Suggestion[];reflections:Reflection[];routine:RoutineItem[]}|null>(null);
  const [error,setError]=useState(''); const [busy,setBusy]=useState(false); const [status,setStatus]=useState('');
  const [goalTitle,setGoalTitle]=useState(''); const [goalId,setGoalId]=useState('');
  const [practice,setPractice]=useState({title:'',minutes:10,smaller_version:'',smaller_minutes:1});
  const draft=useStoredDraft(`me-reflection:${workspaceId}`,initialReflection,validReflection);
  const requestId=useRef(newRequestId()); const goalRequest=useRef(newRequestId()); const practiceRequest=useRef(newRequestId()); const generation=useRef(0);
  const load=useCallback(async()=>{
    const current=++generation.current; setError('');
    try { const [goals,practices,suggestions,reflections,routine]=await Promise.all([api.personalGoals(workspaceId),api.practices(),api.suggestions(),api.reflections(),api.routineItems()]);
      if(current===generation.current) setData({goals,practices,suggestions,reflections,routine});
    } catch(e) {if(current===generation.current)setError(e instanceof Error?e.message:"Couldn't load personal records.");}
  },[workspaceId]);
  useEffect(()=>{void load();return()=>{generation.current++;};},[load]);
  const run=async(action:()=>Promise<unknown>,message:string)=>{
    if(busy)return; setBusy(true);setError('');setStatus('');
    try {await action();setStatus(message);}catch(e){setError(e instanceof Error?e.message:"Couldn't save. Your input is still here.");}finally{setBusy(false);}
  };
  const saveReflection=(event:FormEvent)=>{event.preventDefault();void run(async()=>{
    const saved=await api.addReflection(draft.value.message,draft.value.next,requestId.current);
    setData(d=>d?{...d,reflections:[saved,...d.reflections]}:d);draft.clear();requestId.current=newRequestId();
  },'Reflection saved.');};
  return <div className="personal-controls">
    <Notice notice={error?{message:error,action:{label:'Retry loading',run:()=>void load()}}:null}/>
    <p role="status">{status}</p>
    {!data&&!error&&<Loading/>}
    {data&&<>
      <section className="card"><h2>Personal goals</h2><p className="muted">Choose what matters to you. These goals stay in Me.</p>
        <ul className="personal-list">{data.goals.map(goal=><li key={goal.id}><div><strong>{goal.title}</strong><small>{goal.state}</small></div><Button disabled={busy} onClick={()=>void run(async()=>{const updated=await api.changePersonalGoal(goal,goal.state==='active'?'paused':'active');setData(d=>d?{...d,goals:d.goals.map(g=>g.id===goal.id?updated:g)}:d);},'Goal updated.')}>{goal.state==='active'?'Pause goal':'Resume goal'}</Button></li>)}</ul>
        {!data.goals.length&&<p>No personal goals yet. Add one to choose a small practice.</p>}
        <form onSubmit={e=>{e.preventDefault();void run(async()=>{const goal=await api.addPersonalGoal(workspaceId,goalTitle,goalRequest.current);setData(d=>d?{...d,goals:[...d.goals,goal]}:d);setGoalId(goal.id);setGoalTitle('');goalRequest.current=newRequestId();},'Goal added.');}}>
          <Field label="Personal goal"><input disabled={busy} maxLength={200} required value={goalTitle} onChange={e=>{setGoalTitle(e.target.value);goalRequest.current=newRequestId();}}/></Field><Button type="submit" disabled={busy||!goalTitle.trim()}>Add personal goal</Button>
        </form>
      </section>
      <section className="card"><h2>Small practices</h2><ul className="personal-list">{data.practices.map(item=><li key={item.id}><div><strong>{item.title}</strong><small>{item.minutes} min · {item.state} · Smaller: {item.smaller_version}</small></div><Button disabled={busy} onClick={()=>void run(async()=>{const updated=await api.changePractice(item);setData(d=>d?{...d,practices:d.practices.map(p=>p.id===item.id?updated:p)}:d);},'Practice updated.')}>{item.state==='active'?'Pause practice':'Resume practice'}</Button></li>)}</ul>
        {data.goals.some(g=>g.state==='active')?<form onSubmit={e=>{e.preventDefault();void run(async()=>{const item=await api.addPractice({...practice,goal_id:goalId||data.goals.find(g=>g.state==='active')!.id},practiceRequest.current);setData(d=>d?{...d,practices:[...d.practices,item]}:d);setPractice({title:'',minutes:10,smaller_version:'',smaller_minutes:1});practiceRequest.current=newRequestId();},'Practice added. Refresh suggestions when ready.');}}>
          <Field label="Practice goal"><select disabled={busy} value={goalId||data.goals.find(g=>g.state==='active')?.id} onChange={e=>{setGoalId(e.target.value);practiceRequest.current=newRequestId();}}>{data.goals.filter(g=>g.state==='active').map(g=><option key={g.id} value={g.id}>{g.title}</option>)}</select></Field>
          <Field label="Practice"><input disabled={busy} required value={practice.title} onChange={e=>{setPractice(p=>({...p,title:e.target.value}));practiceRequest.current=newRequestId();}}/></Field>
          <div className="field-row"><Field label="Minutes"><input disabled={busy} type="number" min={1} max={120} required value={practice.minutes} onChange={e=>{setPractice(p=>({...p,minutes:Number(e.target.value)}));practiceRequest.current=newRequestId();}}/></Field><Field label="Smaller minutes"><input disabled={busy} type="number" min={0} max={practice.minutes} required value={practice.smaller_minutes} onChange={e=>{setPractice(p=>({...p,smaller_minutes:Number(e.target.value)}));practiceRequest.current=newRequestId();}}/></Field></div>
          <Field label="Smaller version"><input disabled={busy} required value={practice.smaller_version} onChange={e=>{setPractice(p=>({...p,smaller_version:e.target.value}));practiceRequest.current=newRequestId();}}/></Field><Button type="submit" disabled={busy||!practice.title.trim()||!practice.smaller_version.trim()}>Add practice</Button>
        </form>:<p>Add an active personal goal to start a practice.</p>}
      </section>
      <section className="card"><div className="card-head"><h2>Suggestions for today</h2><Button disabled={busy} onClick={()=>void run(async()=>{const items=await api.suggestions();setData(d=>d?{...d,suggestions:items}:d);},'Suggestions refreshed.')}>Refresh suggestions</Button></div>
        <p className="muted">Suggestions become commitments only when you accept. Done records your own report.</p>
        <div className="form-actions">{([{kind:'tired',label:'Make it smaller'},{kind:'pain',label:'Rest today'},{kind:'stop',label:'Stop suggestions'}] as const).map(signal=><Button key={signal.kind} disabled={busy} onClick={()=>void run(async()=>{await api.personalSignal(signal.kind);const [items,practices]=await Promise.all([api.suggestions(),api.practices()]);setData(d=>d?{...d,suggestions:items,practices}:d);},signal.kind==='stop'?'Practices paused. Resume a practice when you want.':'Suggestions adjusted.')}>{signal.label}</Button>)}</div>
        {!data.suggestions.length&&<p>No suggestions today. Add or resume a practice, then refresh.</p>}
        <ul className="personal-list">{data.suggestions.map(item=><li key={item.id}><div><strong>{item.text}</strong><small>{item.minutes} min · {item.state} · Smaller: {item.smaller_version}</small></div><div className="form-actions">{(item.state==='suggested'?['accept','skip']:item.state==='accepted'?['done','skip']:[]).map(decision=><Button key={decision} disabled={busy} onClick={()=>void run(async()=>{const updated=await api.decideSuggestion(item.id,decision as 'accept'|'done'|'skip');setData(d=>d?{...d,suggestions:d.suggestions.map(s=>s.id===item.id?updated:s)}:d);},'Suggestion updated.')}>{decision==='accept'?'Accept':decision==='done'?'Done':'Skip'}</Button>)}</div></li>)}</ul>
      </section>
      <section className="card"><h2>Routine nudges</h2><p className="muted">Each type is opt-in and uses your About me work hours and routine. Quiet hours are in Settings.</p><ul className="personal-list">{data.routine.map(item=><li key={item.id}><label><input type="checkbox" checked={item.enabled} disabled={busy} onChange={e=>void run(async()=>{const updated=await api.configureRoutine(item,e.target.checked);setData(d=>d?{...d,routine:d.routine.map(r=>r.id===item.id?updated:r)}:d);},'Nudge preference saved.')}/> {item.title}</label>{typeof item.schedule.every_minutes==='number'&&<Field label={`${item.title} interval (minutes)`}><input type="number" min={20} max={240} defaultValue={item.schedule.every_minutes} disabled={busy} onBlur={e=>{const minutes=Number(e.target.value);if(minutes!==item.schedule.every_minutes)void run(async()=>{const updated=await api.configureRoutine(item,item.enabled,{...item.schedule,every_minutes:minutes});setData(d=>d?{...d,routine:d.routine.map(r=>r.id===item.id?updated:r)}:d);},'Interval saved.');}}/></Field>}</li>)}</ul></section>
      <section className="card"><h2>Reflections</h2><form onSubmit={saveReflection}><Field label="Reflection"><textarea disabled={busy} required maxLength={4000} value={draft.value.message} onChange={e=>{draft.setValue({...draft.value,message:e.target.value});requestId.current=newRequestId();}}/></Field><Field label="One next step (optional)"><input disabled={busy} maxLength={300} value={draft.value.next} onChange={e=>{draft.setValue({...draft.value,next:e.target.value});requestId.current=newRequestId();}}/></Field><p className="muted">{draft.status==='unavailable'?'Local recovery is unavailable. Keep this page open until saved.':draft.recovered?'Recovered your unfinished reflection.':draft.status==='saved'?'Draft saved on this device.':''}</p><div className="form-actions"><Button type="submit" disabled={busy||!draft.value.message.trim()}>Save reflection</Button><Button disabled={busy||!draft.value.message} onClick={()=>draft.clear()}>Discard draft</Button></div></form><ul className="personal-list">{data.reflections.map(item=><li key={item.id}><div><p>{item.summary}</p>{item.next_step&&<p>Next: {item.next_step}</p>}{item.care_response&&<p role="status">{item.care_response}</p>}<small>{new Date(item.created_at).toLocaleDateString('en')}</small></div></li>)}</ul></section>
    </>}
  </div>;
}
