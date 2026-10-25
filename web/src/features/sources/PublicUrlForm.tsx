import { ApiError } from '../../api/errors';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { newRequestId } from '../../api/client';
import { importPublicUrl } from '../../api/materialWorkflows';
import { useStoredDraft } from '../../drafts';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Notice } from '../../ui/Notice';
interface Draft { url: string; requestId: string; uncertain: boolean }
const valid = (v: unknown): v is Draft => !!v && typeof v === 'object' && 'url' in v && typeof v.url === 'string' && 'requestId' in v && typeof v.requestId === 'string' && 'uncertain' in v && typeof v.uncertain === 'boolean';
export function PublicUrlForm({ workspaceId, onSaved }: { workspaceId: string; onSaved: () => void }) {
 const draft = useStoredDraft<Draft>(`source-url:${workspaceId}`, { url: '', requestId: newRequestId(), uncertain: false }, valid);
 const [busy, setBusy] = useState(false); const [message, setMessage] = useState(''); const writer = useRef<AbortController | null>(null);
 useEffect(() => () => writer.current?.abort(), []);
 const submit = async (event: FormEvent) => { event.preventDefault(); if (writer.current || draft.value.uncertain) return;
 try { const url = new URL(draft.value.url); if (!['http:', 'https:'].includes(url.protocol)) throw Error(); } catch { setMessage('Enter a public http or https URL.'); return; }
 const c = new AbortController(); writer.current = c; setBusy(true); setMessage(''); const saved = { ...draft.value, uncertain: true }; draft.setValue(saved);
 try { const result = await importPublicUrl(workspaceId, saved.url, saved.requestId, c.signal); if (!c.signal.aborted) { draft.clear(); setMessage(`Added ${result.name}.`); onSaved(); } }
 catch (error) { if (!c.signal.aborted) { if (error instanceof ApiError && error.status >= 400 && error.status < 500 && ![408, 409].includes(error.status)) draft.setValue({ ...saved, uncertain: false }); setMessage(error instanceof Error ? error.message : 'Could not confirm URL import.'); } }
 finally { writer.current = null; if (!c.signal.aborted) setBusy(false); } };
 return <form onSubmit={e => void submit(e)}><Field label="Public page URL"><input type="url" maxLength={2000} value={draft.value.url} disabled={busy || draft.value.uncertain} onChange={e => draft.setValue({ url: e.target.value, requestId: newRequestId(), uncertain: false })} /></Field>
 <p className="muted">Fetches a public page into this workspace. If the site refuses access, deliberately upload or paste its text instead.</p>
 <Notice notice={message ? { message } : null} />
 {draft.value.uncertain && !busy && <p role="status">Import was sent; its result is unconfirmed. Refresh sources and check for the page before starting a new import. It will not be sent again automatically.</p>}
 {draft.status === 'unavailable' && <p role="status">Local recovery is unavailable. Keep this page open.</p>}
 <Button type="submit" variant="outline" busy={busy} disabled={!draft.value.url.trim() || draft.value.uncertain}>Add public URL</Button>
 {draft.value.url && <Button disabled={busy} onClick={() => { draft.clear(); setMessage(''); }}>Discard URL draft</Button>}</form>;
}
