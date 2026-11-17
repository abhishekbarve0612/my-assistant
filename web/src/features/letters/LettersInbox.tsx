import { useCallback, useEffect, useRef, useState } from 'react';
import { LETTERS_CHANGED, listLetters, type Letter } from '../../api/letters';
import { Link } from '../../router';
import { Button } from '../../ui/Button';
import { getLetterSettings, putLetterSettings, type LetterSettings } from '../../api/letters';
import './letters.css';
export function LettersInbox({onCountChange}:{onCountChange?:(count:number)=>void}){
 const [view,setView]=useState('ongoing');const [items,setItems]=useState<Letter[]>([]);const [next,setNext]=useState<string|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);const seq=useRef(0);
 useEffect(()=>{onCountChange?.(items.length)},[items,onCountChange]);
 const load=useCallback(async(more?:string)=>{const n=++seq.current;setBusy(true);try{const page=await listLetters(view,more);if(n===seq.current){setItems(old=>more?[...old,...page.items.filter(i=>!old.some(o=>o.id===i.id))]:page.items);setNext(page.next);setError('');}}catch{if(n===seq.current)setError('Could not load letters. Your other Inbox items remain available.');}finally{if(n===seq.current)setBusy(false)}},[view]);
 useEffect(()=>{void load();const refresh=()=>{void load()};window.addEventListener(LETTERS_CHANGED,refresh);document.addEventListener('visibilitychange',refresh);const timer=setInterval(refresh,15000);return()=>{++seq.current;clearInterval(timer);window.removeEventListener(LETTERS_CHANGED,refresh);document.removeEventListener('visibilitychange',refresh)}},[load]);
 return <section id="letters" tabIndex={-1} className="letters-inbox" aria-label="Letters"><div className="letters-heading"><h2>Letters</h2><span><Link to="/letters/correspondents">Who writes to you</Link> · <Link to="/write">Write a letter ↗</Link></span></div><LetterSettingsPanel/><div className="letters-tabs" role="group" aria-label="Letter views">{['ongoing','wrapped'].map(v=><Button key={v} aria-pressed={view===v} onClick={()=>{setItems([]);setView(v)}}>{v==='ongoing'?'Ongoing':'Wrapped up'}</Button>)}</div>
 {error&&<p role="alert">{error} <Button onClick={()=>void load()}>Retry letters</Button></p>}{busy&&!items.length&&<p role="status">Loading letters…</p>}{!busy&&!error&&!items.length&&<p className="muted">{view==='ongoing'?'Your letters and replies will arrive here.':'Wrapped-up letters stay here to revisit.'}</p>}
 {items.map(letter=><Link key={letter.id} className="letter-row" to={`/letters/${letter.id}`}><div><h3>{letter.unread&&<span className="letter-unread" aria-label="Unread"/>}{letter.subject}</h3><small>{letter.correspondent?`— ${letter.correspondent}`:'Your letter'} · {new Date(letter.last_message_at).toLocaleDateString()}</small><p>{letter.excerpt}</p></div><small>{({writing:'Being written…',held:'Arrives in the morning',failed:"Couldn't be written",idle:''})[letter.reply_state]}</small></Link>)}{next&&<Button disabled={busy} onClick={()=>void load(next)}>More letters</Button>}</section>;
}

function LetterSettingsPanel(){
 const [settings,setSettings]=useState<LetterSettings|null>(null);const [error,setError]=useState('');
 useEffect(()=>{getLetterSettings().then(setSettings).catch(()=>{})},[]);
 if(!settings)return null;
 const change=(key:keyof LetterSettings,value:boolean)=>{setError('');putLetterSettings({[key]:value}).then(setSettings).catch(()=>setError('Could not save that setting.'))};
 return <details className="letter-settings"><summary>Follow-ups</summary><label><input type="checkbox" checked={settings.follow_ups} onChange={e=>change('follow_ups',e.target.checked)}/>Let a correspondent check in about a step I took on (at most once a day)</label><label><input type="checkbox" checked={settings.telegram} onChange={e=>change('telegram',e.target.checked)}/>Mention waiting check-ins in the Telegram morning message (never letter text)</label>{error&&<p role="alert">{error}</p>}</details>;
}
