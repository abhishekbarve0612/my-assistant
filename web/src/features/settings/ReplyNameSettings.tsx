import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError, getSettings, newRequestId, patchSettings } from '../../api/client';
import { useStoredDraft } from '../../drafts';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Loading, Notice, type NoticeState } from '../../ui/Notice';
type NameDraft = { name: string; base: string } | null;
const valid = (value: unknown): value is NameDraft => value === null || typeof value === 'object' && value !== null && 'name' in value && typeof value.name === 'string' && value.name.length <= 40 && 'base' in value && typeof value.base === 'string';
export function ReplyNameSettings() {
 const draft = useStoredDraft<NameDraft>('settings:reply-name', null, valid);
 const draftRef = useRef(draft); draftRef.current = draft;
 const [saved, setSaved] = useState<string | null>(null); const [name, setName] = useState('');
 const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true); const [uncertain, setUncertain] = useState(false);
 const [notice, setNotice] = useState<NoticeState | null>(null); const [status, setStatus] = useState('');
 const read = useRef<AbortController | null>(null); const write = useRef<AbortController | null>(null);
 const load = useCallback(async () => {
  read.current?.abort(); const controller = new AbortController(); read.current = controller;
  setLoading(true); setNotice(null); setStatus('');
  try { const found = await getSettings(controller.signal); if (controller.signal.aborted) return;
   const base = found.name ?? ''; const recovered = draftRef.current.value;
   setSaved(base); setName(recovered?.base === base ? recovered.name : base); setUncertain(false);
   if (recovered && recovered.base === base && recovered.name !== base) setStatus('Recovered unsaved name.');
   else { draftRef.current.clear(); if (recovered && recovered.base !== base) setStatus('The saved name changed elsewhere. Your earlier draft was not applied.'); }
  } catch (error) { if (!controller.signal.aborted) setNotice({message: error instanceof ApiError ? error.message : "Couldn't load the saved name.", action: {label:'Reload saved name', run: () => void load()}}); }
  finally { if (!controller.signal.aborted) setLoading(false); }
 }, []);
 useEffect(() => { void load(); return () => {read.current?.abort(); write.current?.abort();}; }, [load]);
 const submit = async (event: FormEvent) => {
  event.preventDefault(); if (saved === null || busy || loading || uncertain || name === saved || name.length > 40) return;
  const controller = new AbortController(); write.current = controller; setBusy(true); setNotice(null); setStatus(''); let sent = false;
  try { await patchSettings({name}, newRequestId(), controller.signal); sent = true;
   const found = await getSettings(controller.signal); if (controller.signal.aborted) return;
   const confirmed = found.name ?? ''; setSaved(confirmed);
   if (confirmed !== name) { setUncertain(true); setNotice({message:'The saved name differs from your draft. Reload the saved name before trying again.', action:{label:'Reload saved name',run:() => void load()}}); return; }
   draftRef.current.clear(); setStatus(name ? 'Name saved.' : 'Name cleared.');
  } catch (error) { if (controller.signal.aborted) return;
   const ambiguous = sent || !(error instanceof ApiError) || error.code === 'offline' || error.status >= 500; setUncertain(ambiguous);
   setNotice({message:ambiguous ? "Couldn't confirm the saved name. Your draft is kept. Reload the saved name before another change." : error.message, ...(ambiguous ? {action:{label:'Reload saved name',run:() => void load()}} : {})});
  } finally {write.current = null; if (!controller.signal.aborted) setBusy(false);}
 };
 const locked = loading || busy || uncertain;
 return <section className="settings-section" aria-labelledby="settings-reply-name"><h2 id="settings-reply-name" tabIndex={-1}>Your name</h2>
 <Notice notice={notice}/>{loading && <Loading label="Loading saved name…"/>}
 {saved !== null && <form className="settings-form" onSubmit={submit}>
 <p className="muted">Saved name: {saved || 'No name set'}.</p>
 <Field label="Name used in replies" hint="Optional, up to 40 characters. Clear this field and save to stop using a name."><input maxLength={40} value={name} disabled={locked} onChange={event => {setName(event.target.value); draft.setValue({name:event.target.value,base:saved}); setStatus('');}}/></Field>
 <div className="form-actions"><Button type="submit" variant="outline" busy={busy} disabled={locked || name === saved}>Save name</Button><Button type="button" disabled={locked || name === saved} onClick={() => {setName(saved); draft.clear(); setStatus('Name draft discarded.');}}>Discard name</Button></div>
 {draft.status === 'unavailable' && <p className="field-error">This name draft cannot be recovered after closing the app. Keep this page open until you save or discard it.</p>}
 </form>}<p className="save-status" role="status">{status}</p></section>;
}
