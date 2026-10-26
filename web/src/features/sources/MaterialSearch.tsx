import { useEffect, useRef, useState, type FormEvent } from 'react';
import { searchMaterial, getMeaningStatus, type MaterialHit, type MeaningStatus } from '../../api/materialWorkflows';
import { Button } from '../../ui/Button';
import { Field } from '../../ui/Form';
import { Notice } from '../../ui/Notice';
import { MaterialRefLink } from './MaterialRefLink';
export function MaterialSearch({ workspaceId }: { workspaceId: string }) {
 const [query, setQuery] = useState(''); const [hits, setHits] = useState<MaterialHit[] | null>(null);
 const [busy, setBusy] = useState(false); const [error, setError] = useState('');
 const [meaning, setMeaning] = useState<MeaningStatus | null>(null); const [meaningError, setMeaningError] = useState(false); const [attempt, setAttempt] = useState(0);
 const reader = useRef<AbortController | null>(null); const composing = useRef(false);
 useEffect(() => { const c = new AbortController(); setMeaningError(false); void getMeaningStatus(c.signal).then(v => { if (!c.signal.aborted) setMeaning(v); }).catch(() => { if (!c.signal.aborted) setMeaningError(true); }); return () => { c.abort(); reader.current?.abort(); }; }, [workspaceId, attempt]);
 const clear = () => { reader.current?.abort(); setQuery(''); setHits(null); setBusy(false); setError(''); };
 const search = async (event: FormEvent) => { event.preventDefault(); if (composing.current || !query.trim()) return; reader.current?.abort(); const c = new AbortController(); reader.current = c; setBusy(true); setError(''); setHits(null);
 try { const found = await searchMaterial(workspaceId, query.trim(), c.signal); if (!c.signal.aborted) setHits(found); } catch { if (!c.signal.aborted) setError("Couldn't search material. Your reading and notes are still available; try searching again."); } finally { if (!c.signal.aborted) setBusy(false); } };
 return <section className="material-search" aria-label="Material search"><form onSubmit={e => void search(e)}>
 <Field label="Search this workspace"><input maxLength={500} value={query} onCompositionStart={() => { composing.current = true; }} onCompositionEnd={() => { composing.current = false; }} onChange={e => { reader.current?.abort(); setBusy(false); setHits(null); setQuery(e.target.value); }} /></Field>
 <div className="form-actions"><Button type="submit" variant="outline" busy={busy} disabled={!query.trim()}>Search material</Button><Button onClick={clear}>Clear search</Button></div></form>
 <p className="muted" role="status">{meaningError ? 'Search-by-meaning status could not be read.' : meaning ? !meaning.model ? 'Search by meaning is off. Text search is available.' : meaning.pending ? `Search by meaning across your material is indexing: ${meaning.indexed} indexed, ${meaning.pending} pending · ${meaning.model}.` : `Search by meaning across your material is ready: ${meaning.indexed} indexed · ${meaning.model}.` : 'Checking search-by-meaning readiness…'}</p>
 {meaningError && <Button onClick={() => setAttempt(v => v + 1)}>Retry search readiness</Button>}
 <Notice notice={error ? { message: error } : null} />
 {hits?.length === 0 && <p role="status">No material matched. Try different words in this workspace.</p>}
 {!!hits?.length && <ul>{hits.map(hit => <li key={`${hit.source_id}:${hit.revision}:${hit.location_id}`}><MaterialRefLink value={{ kind: hit.kind === 'source' ? 'source_location' : hit.kind, id: hit.source_id, revision: hit.revision, location_id: hit.location_id, title: hit.title || hit.heading, status: 'available' }} />{hit.kind !== 'source' && <MaterialRefLink value={{ kind: 'source_location', id: hit.source_id, revision: hit.revision, location_id: hit.location_id, title: 'Read exact passage', status: 'available' }} />}<p className="muted">{hit.heading}{hit.page ? ` · page ${hit.page}` : ''}</p><p>{hit.text}</p></li>)}</ul>}
 </section>;
}
