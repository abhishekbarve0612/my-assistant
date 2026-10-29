import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { findTopicPages, makeTopicNote, saveTopicPages, topicNoteEstimate, type FoundPage, type MapNodeDetail, type TopicEstimate } from "../../api/maps";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";

const POLL_MS = 3000;
const PICKED = 3;

/**
 * Notes for one topic (map-from-a-goal plan, part 2). The notes engine writes them from the
 * topic's sources; a topic with none first gets pages from web search, which he picks and
 * saves. The cost is shown before anything is made.
 */
export function TopicNotes({ node, onChanged, onError }: { node: MapNodeDetail; onChanged: () => void; onError: (message: string) => void }) {
  const [estimate, setEstimate] = useState<TopicEstimate | null>(null);
  const [pages, setPages] = useState<FoundPage[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<"find" | "save" | "make" | null>(null);
  const [failed, setFailed] = useState<string[]>([]);
  const [version, setVersion] = useState(0);
  const making = node.notes_jobs.length > 0;
  useEffect(() => {
    const controller = new AbortController();
    topicNoteEstimate(node.id, controller.signal).then(setEstimate).catch(() => undefined);
    return () => controller.abort();
  }, [node.id, version]);
  useEffect(() => {
    if (!making) return;
    const timer = setTimeout(onChanged, POLL_MS);
    return () => clearTimeout(timer);
  }, [making, node, onChanged]);
  const fail = (failure: unknown, fallback: string) => onError(failure instanceof ApiError ? failure.message : fallback);
  const find = async () => {
    setBusy("find");
    try {
      const found = await findTopicPages(node.id);
      setPages(found.pages);
      setPicked(new Set(found.pages.filter((p) => !p.saved).slice(0, PICKED).map((p) => p.url)));
    } catch (failure) { fail(failure, "Couldn't search the web."); }
    finally { setBusy(null); }
  };
  const save = async () => {
    setBusy("save");
    try {
      const done = await saveTopicPages(node.id, [...picked]);
      setFailed(done.failed.map((f) => `${f.url}: ${f.message}`));
      setPages(null);
      setVersion((v) => v + 1);
      onChanged();
    } catch (failure) { fail(failure, "Couldn't save those pages."); }
    finally { setBusy(null); }
  };
  const make = async () => {
    setBusy("make");
    try { await makeTopicNote(node.id); onChanged(); }
    catch (failure) { fail(failure, "Couldn't start the notes."); }
    finally { setBusy(null); }
  };
  const toggle = (url: string) => setPicked((was) => { const next = new Set(was); if (next.has(url)) next.delete(url); else if (next.size < PICKED) next.add(url); return next; });
  const price = estimate && !estimate.needs_pages
    ? estimate.live && estimate.upper_bound_usd != null ? `at most $${estimate.upper_bound_usd.toFixed(2)}` : estimate.live ? "price unknown for this model" : "free in demo mode: made from the sources' own sentences"
    : null;
  return <section className="topic-notes" aria-label={`Notes for ${node.title}`}>
    <h4>Notes</h4>
    {node.notes.length > 0 && <ul className="topic-note-list">{node.notes.map((n) => <li key={n.id}><Link to={paths.note(n.id)}>{n.title}</Link></li>)}</ul>}
    {making && <p className="muted" role="status">Making notes for this topic… They show here when ready.</p>}
    {failed.length > 0 && <p className="field-error">Not saved: {failed.join("; ")}</p>}
    {!making && estimate?.needs_pages && !pages && <>
      <p className="muted">This topic has no sources yet. Find a few pages to learn it from; you choose which to keep.</p>
      <Button variant="outline" busy={busy === "find"} onClick={() => void find()}>Find pages</Button>
    </>}
    {pages && <fieldset className="topic-pages"><legend>Pick up to {PICKED} pages to keep as sources</legend>
      {pages.length === 0 && <p className="muted">The search found nothing. Add a source yourself, or try again later.</p>}
      {pages.map((p) => <label key={p.url} className="topic-page">
        <input type="checkbox" checked={picked.has(p.url)} disabled={p.saved || (!picked.has(p.url) && picked.size >= PICKED)} onChange={() => toggle(p.url)} />
        <span><strong>{p.title || p.url}</strong>{p.saved && <span className="muted"> (already saved)</span>}<br /><span className="muted">{p.url}</span>{p.snippet && <><br />{p.snippet}</>}</span>
      </label>)}
      <p className="session-actions"><Button variant="primary" busy={busy === "save"} disabled={!picked.size} onClick={() => void save()}>Save these pages</Button><Button variant="outline" onClick={() => setPages(null)}>Cancel</Button></p>
    </fieldset>}
    {!making && estimate && !estimate.needs_pages && <p className="session-actions">
      <span className="muted">From {estimate.sources} source{estimate.sources === 1 ? "" : "s"} · {price}</span>
      <Button variant="outline" busy={busy === "make"} onClick={() => void make()}>{node.notes.length ? "Make another note" : "Make notes"}</Button>
      <Button variant="ghost" busy={busy === "find"} onClick={() => void find()}>Find more pages</Button>
    </p>}
  </section>;
}
