import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import * as api from '../../api/mentor';
import { newRequestId } from '../../api/client';
import type { ExportJob, MemoryRecord, MemorySettings, ReminderPreferences } from '../../api/mentorTypes';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Dialog } from '../../ui/Dialog';
import { Loading, Notice } from '../../ui/Notice';
import './owner-controls.css';
import { MemoryBasis } from '../memory/MemoryBasis';
const message=(e:unknown)=>e instanceof Error?e.message:"Couldn't save. Your input is still here.";

export function ReminderPreferencesSection() {
  const [value,setValue]=useState<ReminderPreferences|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [status,setStatus]=useState('');const requestId=useRef(newRequestId());
  const load=useCallback(async()=>{setError('');try{setValue(await api.reminderPreferences());}catch(e){setError(message(e));}},[]);
  useEffect(()=>{void load();},[load]);
  const change=(patch:Partial<ReminderPreferences>)=>{setValue(v=>v?{...v,...patch}:v);requestId.current=newRequestId();setStatus('');};
  const save=async(e:FormEvent)=>{e.preventDefault();if(!value||busy)return;setBusy(true);setError('');try{setValue(await api.saveReminderPreferences(value,requestId.current));requestId.current=newRequestId();setStatus('Reminder preferences saved.');}catch(e){setError(message(e));}finally{setBusy(false);}};
  return <section className="settings-section owner-controls" aria-labelledby="reminder-settings"><h2 id="reminder-settings">Reminders</h2><p>Times follow your configured time zone. Every nudge can be paused in Me.</p><Notice notice={error?{message:error,action:{label:'Retry loading',run:()=>void load()}}:null}/>{!value&&!error&&<Loading/>}{value&&<form noValidate onSubmit={save} className="settings-form"><fieldset disabled={busy}>
    <div className="field-row"><Field label="Quiet hours start"><input type="time" required value={value.quiet_start} onChange={e=>change({quiet_start:e.target.value})}/></Field><Field label="Quiet hours end"><input type="time" required value={value.quiet_end} onChange={e=>change({quiet_end:e.target.value})}/></Field></div>
    <Field label="Maximum action reminders per day"><input type="number" min={0} max={3} required value={value.max_action_reminders} onChange={e=>change({max_action_reminders:Number(e.target.value)})}/></Field>
    <Field label="Commission reminder time"><input type="time" required value={value.commission_time} onChange={e=>change({commission_time:e.target.value})}/></Field>
    <label className="check-control"><input type="checkbox" checked={value.browser_notifications} onChange={e=>change({browser_notifications:e.target.checked})}/> Allow browser notifications</label><p className="muted">Your browser must also allow notifications for this site.</p>
    <label className="check-control"><input type="checkbox" checked={value.morning_prompt!==null} onChange={e=>change({morning_prompt:e.target.checked?'08:30':null})}/> Morning planning prompt</label>
    {value.morning_prompt!==null&&<Field label="Morning prompt time"><input type="time" required value={value.morning_prompt} onChange={e=>change({morning_prompt:e.target.value})}/></Field>}
    <div className="field-row"><Field label="Weekly check-in day"><select value={value.weekly_checkin_day??'off'} onChange={e=>change({weekly_checkin_day:e.target.value==='off'?null:Number(e.target.value)})}><option value="off">Off</option>{['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map((day,i)=><option key={day} value={i}>{day}</option>)}</select></Field><Field label="Weekly check-in time"><input type="time" required value={value.weekly_checkin_time} onChange={e=>change({weekly_checkin_time:e.target.value})}/></Field></div>
    <Button type="submit" busy={busy}>Save reminder preferences</Button></fieldset><p role="status">{status}</p></form>}</section>;
}

export function MemorySection(){
  const [records,setRecords]=useState<MemoryRecord[]|null>(null);const [settings,setSettings]=useState<MemorySettings|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [status,setStatus]=useState('');
  const [editing,setEditing]=useState<MemoryRecord|null>(null);const [text,setText]=useState('');const [forgetting,setForgetting]=useState<MemoryRecord|null>(null);const requestId=useRef(newRequestId());
  const load=useCallback(async()=>{setError('');try{const [items,prefs]=await Promise.all([api.memoryRecords(),api.memoryPreferences()]);setRecords(items);setSettings(prefs);}catch(e){setError(message(e));}},[]);
  useEffect(()=>{void load();},[load]);
  const run=async(action:()=>Promise<unknown>,success:string)=>{if(busy)return;setBusy(true);setError('');try{await action();requestId.current=newRequestId();setStatus(success);}catch(e){setError(message(e));}finally{setBusy(false);}};
  return <section className="settings-section owner-controls" aria-labelledby="memory-settings"><h2 id="memory-settings">Memory</h2><p>Inspect and correct remembered facts. Forgetting also invalidates derived memory; exported copies and backups are separate.</p><Notice notice={error&&!editing&&!forgetting?{message:error,action:{label:'Retry loading',run:()=>void load()}}:null}/>{records===null&&!error&&<Loading/>}
    {settings&&<div className="memory-preferences">{([{key:'memory_enabled',label:'Keep derived memory'},{key:'personal_in_learning',label:'Allow personal context in learning'}] as const).map(pref=><label key={pref.key} className="check-control"><input type="checkbox" checked={settings[pref.key]} disabled={busy} onChange={e=>void run(async()=>{setSettings(await api.saveMemoryPreferences({[pref.key]:e.target.checked}));},'Memory preference saved.')}/>{pref.label}</label>)}</div>}
    {records?.length===0&&<p>No remembered facts yet. Your About me profile is still available in Me.</p>}
    <ul className="memory-list">{records?.map(record=><li key={record.id}><div><p>{record.text}</p><small>{record.personal?'Personal':'Learning'} · {record.kind}</small><MemoryBasis key={`${record.id}:${record.revision}`} id={record.id}/></div><div className="form-actions"><Button disabled={busy} onClick={()=>{setEditing(record);setText(record.text);requestId.current=newRequestId();}}>Correct</Button><Button disabled={busy} onClick={()=>{setForgetting(record);requestId.current=newRequestId();}}>Forget</Button></div></li>)}</ul><p role="status">{status}</p>
    {editing&&<Dialog title="Correct remembered fact" onClose={()=>setEditing(null)} busy={busy}><form noValidate onSubmit={e=>{e.preventDefault();void run(async()=>{const updated=await api.editMemory(editing,text,requestId.current);setRecords(items=>items?.map(item=>item.id===updated.id?updated:item)??[]);setEditing(null);},'Memory corrected.');}}><Notice notice={error?{message:error}:null}/><Field label="Corrected memory"><textarea required maxLength={1000} disabled={busy} value={text} onChange={e=>{setText(e.target.value);requestId.current=newRequestId();}}/></Field><Button type="submit" busy={busy} disabled={!text.trim()}>Save correction</Button><Button disabled={busy} onClick={()=>setEditing(null)}>Cancel</Button></form></Dialog>}
    {forgetting&&<Dialog title="Forget this memory?" onClose={()=>setForgetting(null)} busy={busy}><Notice notice={error?{message:error}:null}/><p>{forgetting.text}</p><p>This removes the remembered fact and memory derived from it. Original messages and owner-edited notes remain.</p><div className="form-actions"><Button busy={busy} onClick={()=>void run(async()=>{await api.forgetMemory(forgetting.id,requestId.current);setRecords(await api.memoryRecords());setForgetting(null);},'Memory forgotten.')}>Forget memory</Button><Button disabled={busy} onClick={()=>setForgetting(null)}>Cancel</Button></div></Dialog>}
  </section>;
}

export function DataControlsSection({onDataChanged}:{onDataChanged?:()=>void}={}){
  const [kind,setKind]=useState('note');const [target,setTarget]=useState('');const [targets,setTargets]=useState<{id:string;title:string}[]|null>(null);const [confirm,setConfirm]=useState<{id:string;title:string;kind:string}|null>(null);
  const [partial,setPartial]=useState('');const targetGeneration=useRef(0);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [status,setStatus]=useState('');const [job,setJob]=useState<ExportJob|null>(null);const [polling,setPolling]=useState(false);const requestId=useRef(newRequestId());const exportRequest=useRef(newRequestId());
  const load=useCallback(async()=>{
    const token=++targetGeneration.current;
    setError('');setPartial('');setTargets(null);setTarget('');
    try {
      const items=await api.deletionTargets(kind,note=>{if(token===targetGeneration.current)setPartial(note);});
      if(token===targetGeneration.current)setTargets(items);
    } catch(e){if(token===targetGeneration.current)setError(message(e));}
  },[kind]);
  useEffect(()=>{void load();return()=>{++targetGeneration.current;};},[load]);
  useEffect(()=>{if(!job||['succeeded','failed','cancelled','needs_reconciliation'].includes(job.state)||!polling)return;let active=true;const timer=window.setTimeout(()=>{api.exportStatus(job.id).then(next=>{if(active)setJob(next);}).catch(e=>{if(active){setError(message(e));setPolling(false);}});},1500);return()=>{active=false;window.clearTimeout(timer);};},[job,polling]);
  const run=async(action:()=>Promise<unknown>)=>{if(busy)return;setBusy(true);setError('');setStatus('');try{await action();requestId.current=newRequestId();}catch(e){setError(message(e));}finally{setBusy(false);}};
  return <section className="settings-section owner-controls" aria-labelledby="data-controls"><h2 id="data-controls">Your data</h2><Notice notice={error&&!confirm?{message:error}:null}/><p>Export your records and original documents as a ZIP file. Credentials and calendar tokens are excluded.</p><div className="form-actions"><Button busy={busy} disabled={!!job&& !['succeeded','failed','cancelled','needs_reconciliation'].includes(job.state)} onClick={()=>void run(async()=>{setJob(await api.createExport(exportRequest.current));exportRequest.current=newRequestId();setPolling(true);})}>Create export</Button>{job?.state==='succeeded'&&<a className="button button-outline" href={`/api/v1/exports/${job.id}/download`}>Download export</a>}{job&&!['succeeded','failed','cancelled','needs_reconciliation'].includes(job.state)&&<><span role="status">Preparing export…</span><Button onClick={()=>void run(async()=>{setJob(await api.exportStatus(job.id));setPolling(true);})}>Refresh export status</Button></>}{job&&['failed','cancelled','needs_reconciliation'].includes(job.state)&&<p role="status">Export {job.state}. Your records are still available; create another export to retry.</p>}</div>
    <h3>Delete a record</h3><Notice notice={partial?{message:partial}:null} tone="info"/><p>Choose an item, then review exactly what will be removed. Deleting a workspace also removes its conversations, materials, goals and activity. Exported files and backups are separate copies.</p>
    <div className="settings-form"><Field label="Record type"><select disabled={busy} value={kind} onChange={e=>{setKind(e.target.value);requestId.current=newRequestId();}}>{['note','source','thread','workspace','reflection'].map(type=><option key={type} value={type}>{type.charAt(0).toUpperCase()+type.slice(1)}</option>)}</select></Field>
      {targets===null&&!error?<Loading/>:targets===null?null:targets.length?<Field label="Record to delete"><select disabled={busy} value={target} onChange={e=>{setTarget(e.target.value);requestId.current=newRequestId();}}><option value="">Choose a record</option>{targets.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></Field>:<p>No {kind}s available to delete.</p>}
      <div className="form-actions"><Button disabled={busy||!target} onClick={()=>{const selected=targets?.find(t=>t.id===target);if(selected)setConfirm({...selected,kind});}}>Review deletion</Button><Button disabled={busy} onClick={()=>void load()}>Refresh records</Button></div></div><p role="status">{status}</p>
    {confirm&&<Dialog title="Delete this record permanently?" onClose={()=>setConfirm(null)} busy={busy}><Notice notice={error?{message:error}:null}/><p><strong>{confirm.title}</strong> ({confirm.kind})</p><p>{confirm.kind==='workspace'?'This removes the workspace and its conversations, materials, goals, and activity.':'This removes the selected record and invalidates dependent context.'} This cannot be undone. Exported files and backups will remain.</p><div className="form-actions"><Button busy={busy} onClick={()=>void run(async()=>{await api.deleteRecord(confirm.kind,confirm.id,requestId.current);setTargets(items=>items?.filter(item=>item.id!==confirm.id)??[]);setTarget('');setConfirm(null);setStatus('Record deleted.');onDataChanged?.();})}>Delete permanently</Button><Button disabled={busy} onClick={()=>setConfirm(null)}>Cancel</Button></div></Dialog>}
  </section>;
}
