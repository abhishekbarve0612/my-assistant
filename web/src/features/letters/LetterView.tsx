import { useCallback, useEffect, useRef, useState } from 'react';
import { newRequestId } from '../../api/client';
import { getLetter, letterAction, patchLetter, lettersChanged, type Letter, type Proposal } from '../../api/letters';
import { Link, navigate } from '../../router';
import { request } from '../../api/client';
import { Button } from '../../ui/Button';
import { Dialog } from '../../ui/Dialog';
import { LetterComposer } from './LetterComposer';
import { CheckIn } from './CheckIn';
import { ReadAloud } from './ReadAloud';
import { listWorkspaces } from '../../api/client';
import type { Workspace } from '../../api/contracts';
import './letters.css';
const enc=encodeURIComponent;
export function LetterView({id}:{id:string}){
 const [letter,setLetter]=useState<Letter|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [deleting,setDeleting]=useState(false);const [editing,setEditing]=useState(false);const [subject,setSubject]=useState('');const generation=useRef(0);const read=useRef(0);const ids=useRef(new Map<string,string>());
 const refresh=useCallback(async()=>{const n=++generation.current;try{const value=await getLetter(id);if(n===generation.current){setLetter(value);setError('')}}catch(e){if(n===generation.current)setError(e instanceof Error?e.message:'Could not load letter')}},[id]);
 useEffect(()=>{void refresh();return()=>{++generation.current}},[refresh]);
 useEffect(()=>{if(!letter||!['writing','held'].includes(letter.reply_state))return;let stopped=false;let timer:ReturnType<typeof setTimeout>;let delay=2000;const tick=async()=>{await refresh();if(!stopped){delay=Math.min(delay*1.5,15000);timer=setTimeout(tick,delay)}};timer=setTimeout(tick,delay);return()=>{stopped=true;clearTimeout(timer)}},[letter?.reply_state,refresh]);
 useEffect(()=>{if(!letter||typeof IntersectionObserver==='undefined')return;const observer=new IntersectionObserver(entries=>{if(document.visibilityState==='hidden')return;const seq=Math.max(0,...entries.filter(e=>e.isIntersecting).map(e=>Number((e.target as HTMLElement).dataset.letterSeq)));if(seq<=read.current)return;read.current=seq;letterAction(id,'read',{seq}).then(()=>lettersChanged()).catch(()=>{read.current=0})},{threshold:0.05});const observe=()=>{observer.disconnect();document.querySelectorAll('[data-letter-seq]').forEach(node=>observer.observe(node))};observe();document.addEventListener('visibilitychange',observe);return()=>{observer.disconnect();document.removeEventListener('visibilitychange',observe)}},[letter,id]);
 const run=async(key:string,work:(requestId:string)=>Promise<unknown>)=>{if(busy)return;setBusy(true);setError('');const requestId=ids.current.get(key)??newRequestId();ids.current.set(key,requestId);try{await work(requestId);ids.current.delete(key);await refresh();lettersChanged()}catch(e){setError(e instanceof Error?e.message:'Could not confirm this change. Retry to check it.')}finally{setBusy(false)}};
 if(!letter)return <section className="page"><Link to="/inbox">← Inbox</Link>{error?<p role="alert">{error} <Button onClick={()=>void refresh()}>Retry</Button></p>:<p role="status">Loading letter…</p>}</section>;
 const pending=['writing','held'].includes(letter.reply_state);
 return <section className="letter-page"><div className="letters-heading"><Link to="/inbox">← Inbox</Link><Button disabled={busy||pending} onClick={()=>void run('wrap',rid=>letterAction(id,letter.state==='wrapped'?'reopen':'wrap',{request_id:rid}))}>{letter.state==='wrapped'?'Reopen':'Wrap up'}</Button></div><h1>{letter.subject}</h1>
 <details className="letter-options"><summary>Letter options</summary><Button onClick={()=>{setSubject(letter.subject);setEditing(true)}}>Edit subject</Button><label><input type="checkbox" checked={letter.private} disabled={busy} onChange={e=>{const value=e.target.checked;void run('privacy',()=>patchLetter(id,{private:value}))}}/>Keep this one to itself</label><p className="muted">Later letters won't read this one.</p><Button onClick={()=>setDeleting(true)}>Delete letter</Button></details>
 {error&&<p role="alert">{error}</p>}
 {letter.messages.map(message=>message.author==='owner'?<details key={message.id} className="owner-letter"><summary>Your letter · {new Date(message.created_at).toLocaleDateString()}</summary><p>{message.body}</p></details>:<article key={message.id} data-letter-seq={message.seq} className={`letter-reply letter-${message.wording}`}><div className="letter-paper"><p className="letter-date">{new Date(message.created_at).toLocaleDateString(undefined,{day:'numeric',month:'long'})}</p>{message.wording==='demo'&&<strong>Demo mode</strong>}<div className="letter-body">{message.body}</div>{message.wording!=='care'&&<>{message.signature&&<p className="letter-signature">— {message.signature}</p>}<ReadAloud text={message.body} voice={message.voice}/><small className="letter-attribution">{message.wording==='follow_up'?'a short check-in note from your assistant':`written by your assistant · ${message.model??'Demo'}`}</small></>}</div>
 {message.wording!=='care'&&message.reading&&<details className="letter-reading"><summary>How I read your letter</summary><p>{message.reading.about}</p><p>{message.reading.underneath}</p><p>{message.reading.needs.join(' · ')}</p>{message.reading.asked_for&&<p>What you asked for: {message.reading.asked_for}</p>}{message.reading.patterns.map((p,i)=><p key={i}>{p.text}{p.refs.map(ref=><span className="letter-ref" key={ref}>{ref.startsWith('letter:')?<Link to={`/letters/${ref.slice(7)}`}>{ref}</Link>:ref}</span>)}</p>)}{message.reading.not_shown&&<p>What the records don't show: {message.reading.not_shown}</p>}<p>{message.reading.why}</p></details>}
 {message.wording==='follow_up'&&letter.commitments?.filter(c=>c.follow_up_message_id===message.id).map(c=><CheckIn key={c.action_id} commitment={c} onDone={()=>void refresh()}/>)}
 {message.wording!=='care'&&message.wording!=='follow_up'&&<><div className="letter-signals" role="group" aria-label="How it landed">{[['helped','Helped'],['not_that','Not that'],['too_harsh','Too harsh'],['too_soft','Too soft']].map(([kind,label])=><Button key={kind} disabled={busy} aria-pressed={message.signal===kind} onClick={()=>void run(`signal:${message.id}`,()=>letterAction(id,`messages/${enc(message.id)}/signal`,{kind}))}>{label}</Button>)}</div>{message.proposals.map(p=><ProposalCard key={p.id} proposal={p} busy={busy} use={(body)=>run(`use:${p.id}`,rid=>letterAction(id,`proposals/${enc(p.id)}/use`,{...body,request_id:rid}))} dismiss={()=>run(`dismiss:${p.id}`,()=>letterAction(id,`proposals/${enc(p.id)}/dismiss`))}/>)}</>}
 </article>)}
 {!!letter.commitments?.length&&<section className="letter-options" aria-label="Steps from this letter"><h2>Steps from this letter</h2>{letter.commitments.map(c=><CheckIn key={`list:${c.action_id}`} commitment={c} onDone={()=>void refresh()}/>)}</section>}
 {pending&&<div role="status"><p>{letter.reply_state==='held'?'Arrives in the morning':'Being written…'}</p><Button disabled={busy} onClick={()=>void run('cancel',()=>letterAction(id,'cancel'))}>Stop</Button></div>}
 {letter.reply_state==='failed'&&<div role="alert"><p>Couldn't be written. {typeof letter.reply_error==='object'&&letter.reply_error!==null&&'message' in letter.reply_error?String(letter.reply_error.message):''}</p><Button disabled={busy} onClick={()=>void run('retry',rid=>letterAction(id,'retry',{request_id:rid}))}>Retry reply</Button></div>}
 {letter.state==='ongoing'?<LetterComposer letterId={id} disabled={pending||busy} onSent={setLetter}/>:<p className="muted">This exchange is wrapped up. Reopen it to write back.</p>}
 {editing&&<Dialog title="Edit subject" onClose={()=>setEditing(false)}><label>Subject<input value={subject} maxLength={200} onChange={e=>setSubject(e.target.value)}/></label><Button disabled={busy||!subject.trim()} onClick={()=>void run('subject',async()=>{await patchLetter(id,{subject:subject.trim()});setEditing(false)})}>Save subject</Button></Dialog>}
 {deleting&&<Dialog title="Delete this letter?" onClose={()=>setDeleting(false)}><p>This removes the letter and its replies. Tasks you already accepted stay.</p><Button onClick={()=>setDeleting(false)}>Keep letter</Button><Button disabled={busy} onClick={()=>void run('delete',async rid=>{await request('POST','/deletions',{target_kind:'letter',target_id:id,request_id:rid},undefined,{replay:false});navigate('/inbox')})}>Delete letter</Button></Dialog>}
 </section>;
}
function ProposalCard({proposal:p,busy,use,dismiss}:{proposal:Proposal;busy:boolean;use:(body:object)=>Promise<void>;dismiss:()=>Promise<void>}){
 const [title,setTitle]=useState(p.title);const [cue,setCue]=useState(p.kind==='experiment'?p.body:'');const [action,setAction]=useState(p.title);const [smaller,setSmaller]=useState('');const [chosen,setChosen]=useState<number[]>(p.items.map((_,i)=>i));const [copied,setCopied]=useState('');
 if(p.state==='dismissed')return <details className="letter-proposal"><summary>Set aside: {p.title}</summary><p>{p.body}</p></details>;
 return <section className="letter-proposal" aria-label={p.title}><p className="muted">P.S.</p><h2>{p.title}</h2><p className="letter-body">{p.body}</p>{p.state==='used'?<UsedNote proposal={p}/>:<>
 {p.kind==='next_step'&&<><label>Task title<input value={title} onChange={e=>setTitle(e.target.value)}/></label><p>{p.minutes} min · {p.due}</p><Button disabled={busy||!title.trim()} onClick={()=>void use({title})}>Add to {p.due==='tomorrow'?'tomorrow':'today'}</Button></>}
 {p.kind==='small_plan'&&<><fieldset><legend>Choose items</legend>{p.items.map((item,i)=><label key={i}><input type="checkbox" checked={chosen.includes(i)} onChange={e=>setChosen(old=>e.target.checked?[...old,i]:old.filter(n=>n!==i))}/>{item.title} · {item.minutes} min</label>)}</fieldset><Button disabled={busy||!chosen.length} onClick={()=>void use({items:chosen})}>Add chosen</Button></>}
 {p.kind==='cleaner_version'&&<><Button onClick={()=>void navigator.clipboard.writeText(p.body).then(()=>setCopied('Copied')).catch(()=>setCopied('Select the text above to copy it.'))}>Copy</Button><Button disabled={busy} onClick={()=>void use({})}>Keep with letter</Button><span role="status">{copied}</span></>}
 {p.kind==='talk_it_through'&&<><Button onClick={()=>void navigator.clipboard.writeText(p.body).then(()=>setCopied('Brief copied. Paste it into Talk.')).catch(()=>setCopied('Select the brief above to copy it.'))}>Copy brief</Button><Button disabled={busy} onClick={()=>void use({}).then(()=>navigate('/chat'))}>Open Talk</Button><span role="status">{copied}</span></>}
 {p.kind==='study_session'&&<StudyChoice busy={busy} use={use}/>}
 {p.kind==='experiment'&&<><label>When (the cue)<input value={cue} onChange={e=>setCue(e.target.value)} placeholder="After morning tea…"/></label><label>The action<input value={action} onChange={e=>setAction(e.target.value)}/></label><label>A smaller version for hard days<input value={smaller} onChange={e=>setSmaller(e.target.value)}/></label><Button disabled={busy||!cue.trim()||!smaller.trim()} onClick={()=>void use({cue,action,smaller})}>Propose in Me</Button><p className="muted">It starts only when you accept it in Me.</p></>}
 {p.kind==='keep_writing'&&<Button onClick={()=>document.querySelector<HTMLTextAreaElement>('.letter-page .letter-composer textarea')?.focus()}>Keep writing</Button>}
 <Button disabled={busy} onClick={()=>void dismiss()}>Not now</Button></>}</section>;
}

function UsedNote({proposal:p}:{proposal:Proposal}){
 const r=p.result??{};
 if(r.thread_id&&r.workspace_id)return <p role="status">Study session ready · <Link to={`/workspaces/${enc(r.workspace_id)}/threads/${enc(r.thread_id)}`}>Open it</Link></p>;
 if(r.experiment_id)return <p role="status">Proposed as an experiment · <Link to="/me#personal-goals">Accept it in Me</Link></p>;
 if(r.brief!==undefined)return <p role="status">Taken to Talk · <Link to="/chat">Open Talk</Link></p>;
 return <p role="status">Kept{r.action_ids?.length?' as a task':''} · <Link to="/me#personal-goals">View in Me</Link></p>;
}
function StudyChoice({busy,use}:{busy:boolean;use:(body:object)=>Promise<void>}){
 const [mode,setMode]=useState('ask');const [spaces,setSpaces]=useState<Workspace[]>([]);const [space,setSpace]=useState('');
 useEffect(()=>{listWorkspaces().then(setSpaces).catch(()=>{})},[]);
 return <><label>How<select value={mode} onChange={e=>setMode(e.target.value)}><option value="ask">Ask (answer my doubts)</option><option value="teach">Teach me</option><option value="drill">Drill me</option></select></label>{spaces.length>1&&<label>Workspace<select value={space} onChange={e=>setSpace(e.target.value)}><option value="">The one I used last</option>{spaces.map(w=><option key={w.id} value={w.id}>{w.title}</option>)}</select></label>}<Button disabled={busy} onClick={()=>void use({mode,...(space?{workspace_id:space}:{})})}>Start the session</Button></>;
}
