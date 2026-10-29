import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import {
  acceptMap, adoptStarterMap, buildMap, dismissMap, getMap, getMapNode, listMaps, listStarterMaps, setNodeStatus, startLearn,
  type LearningMap, type MapNode, type MapNodeDetail, type NodeStatus, type StarterMap,
} from "../../api/maps";
import { navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Loading, Notice } from "../../ui/Notice";
import "./maps.css";

const STATUS_LABELS: Record<NodeStatus, string> = { new: "New", learning: "Learning", solid: "Solid", skip: "Skip" };

/**
 * A workspace's learning map (whole-app plan R3): topics in teaching order, his status, what the
 * evidence says, and Learn mode on any topic. With no map yet it offers a starter map or one
 * built from his sources; either waits for his OK.
 */
export function MapPanel({ workspaceId }: { workspaceId: string }) {
  const [maps, setMaps] = useState<LearningMap[] | null>(null);
  const [starters, setStarters] = useState<StarterMap[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    setMaps(null);
    (async () => {
      const found = await listMaps(workspaceId);
      const full = await Promise.all(found.map((m) => getMap(m.id)));
      const seeds = full.some((m) => m.state === "active") ? [] : await listStarterMaps();
      if (live) { setMaps(full); setStarters(seeds); setError(null); }
    })().catch((failure) => { if (live) { setMaps([]); setError(failure instanceof ApiError ? failure.message : "Couldn't load the learning map."); } });
    return () => { live = false; };
  }, [workspaceId, version]);
  const reload = () => setVersion((v) => v + 1);
  const run = async (action: () => Promise<unknown>, after?: string) => {
    try { await action(); setNote(after ?? null); reload(); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "That didn't go through. Try again."); }
  };
  const active = maps?.filter((m) => m.state === "active") ?? [];
  const proposed = maps?.filter((m) => m.state === "proposed") ?? [];
  return <section className="today-section map-panel" aria-labelledby="map-heading">
    <h2 id="map-heading">Learning map</h2>
    <Notice notice={error ? { message: error, action: { label: "Retry the map", run: reload } } : null} />
    <Notice tone="info" notice={note ? { message: note } : null} />
    {maps === null && <Loading label="Loading the map…" />}
    {proposed.map((m) => <article key={m.id} className="card map-proposal">
      <h3>Proposed: {m.title}</h3><p>{m.summary}</p><p className="muted">{m.nodes.length} topics{m.origin === "headings" ? ", made from your sources' headings" : m.origin === "built" ? ", built from your sources" : ""}.</p>
      <ol className="map-preview">{m.nodes.slice(0, 8).map((n) => <li key={n.id}>{n.title}</li>)}{m.nodes.length > 8 && <li className="muted">and {m.nodes.length - 8} more</li>}</ol>
      <p className="session-actions"><Button variant="primary" onClick={() => void run(() => acceptMap(m.id))}>Use this map</Button><Button variant="outline" onClick={() => void run(() => dismissMap(m.id))}>Not this one</Button></p>
    </article>)}
    {active.map((m) => <MapTopics key={m.id} map={m} onChanged={reload} onError={setError} />)}
    {maps !== null && !active.length && !proposed.length && <NoMap workspaceId={workspaceId} starters={starters} run={run} />}
  </section>;
}

function NoMap({ workspaceId, starters, run }: { workspaceId: string; starters: StarterMap[]; run: (action: () => Promise<unknown>, after?: string) => Promise<void> }) {
  const [subject, setSubject] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (subject.trim()) void run(() => buildMap(workspaceId, subject.trim()), "Building a map from your sources. It shows here as a proposal in about a minute.");
  };
  return <div>
    <p>A map lays a subject out in teaching order, so the assistant knows what comes next and what to check first. Pick a starter map or build one from your sources.</p>
    <div className="card-list">{starters.map((s) => <article key={s.id} className="card"><h3>{s.title}</h3><p>{s.summary}</p><p className="muted">{s.topics} topics</p><Button variant="outline" onClick={() => void run(() => adoptStarterMap(workspaceId, s.id))}>Propose {s.title}</Button></article>)}</div>
    <form className="map-build" onSubmit={submit}>
      <label>Or build one from your sources about<input value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} placeholder="e.g. Kafka" /></label>
      <Button type="submit" variant="outline" disabled={!subject.trim()}>Build a map</Button>
    </form>
  </div>;
}

function MapTopics({ map, onChanged, onError }: { map: LearningMap; onChanged: () => void; onError: (message: string) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const done = map.counts.solid + map.counts.skip;
  return <div className="map-topics">
    <div className="card-head"><h3>{map.title}</h3><span className="muted">{done} of {map.nodes.length} done</span></div>
    {map.next && <p>Next up: <strong>{map.next.title}</strong>. {map.next.why}</p>}
    <ol className="map-nodes">{map.nodes.map((n) => <TopicRow key={n.id} node={n} next={map.next?.id === n.id} open={open === n.id} onToggle={() => setOpen(open === n.id ? null : n.id)} onChanged={onChanged} onError={onError} />)}</ol>
  </div>;
}

function TopicRow({ node, next, open, onToggle, onChanged, onError }: { node: MapNode; next: boolean; open: boolean; onToggle: () => void; onChanged: () => void; onError: (message: string) => void }) {
  const [detail, setDetail] = useState<MapNodeDetail | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open) return;
    let live = true;
    getMapNode(node.id).then((d) => { if (live) setDetail(d); }).catch(() => { if (live) setDetail(null); });
    return () => { live = false; };
  }, [open, node.id]);
  const mark = async (status: NodeStatus) => {
    try { await setNodeStatus(node.id, status); onChanged(); }
    catch (failure) { onError(failure instanceof ApiError ? failure.message : "Couldn't change the topic."); }
  };
  const learn = async () => {
    setBusy(true);
    try { const s = await startLearn(node.id); navigate(paths.thread(s.workspace_id, s.thread_id)); }
    catch (failure) { onError(failure instanceof ApiError ? failure.message : "Couldn't open Learn mode."); setBusy(false); }
  };
  return <li className={`map-node map-node-${node.status}${next ? " map-node-next" : ""}`}>
    <button type="button" className="map-node-head" aria-expanded={open} onClick={onToggle}>
      <span className="map-node-title">{node.title}</span>
      <span className={`map-chip map-chip-${node.status}`}>{STATUS_LABELS[node.status]}</span>
      <span className={`map-evidence map-evidence-${node.evidence.state}`}>{node.evidence.words}</span>
    </button>
    {open && <div className="map-node-body">
      <p>{node.why}</p>
      {node.suggestion && <p className="map-suggestion">The evidence suggests marking it {STATUS_LABELS[node.suggestion].toLowerCase()}. <Button variant="outline" onClick={() => void mark(node.suggestion!)}>Mark {STATUS_LABELS[node.suggestion].toLowerCase()}</Button></p>}
      {node.evidence.recent_mistakes.length > 0 && <p className="muted">Recent mistakes: {node.evidence.recent_mistakes.join("; ")}</p>}
      {detail && detail.linked.length > 0 && <p className="muted">Linked practice: {detail.linked.slice(0, 5).map((l) => l.label).join("; ")}{detail.linked.length > 5 ? ` and ${detail.linked.length - 5} more` : ""}</p>}
      {detail && detail.resources.length > 0 && <p className="muted">Study from: {detail.resources.map((r) => [r.title, r.label].filter(Boolean).join(" / ")).join("; ")}</p>}
      <p className="session-actions">
        <Button variant="primary" busy={busy} onClick={() => void learn()}>Learn this</Button>
        <label className="map-status">Status <select value={node.status} onChange={(e) => void mark(e.target.value as NodeStatus)}>{(Object.keys(STATUS_LABELS) as NodeStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}</select></label>
      </p>
    </div>}
  </li>;
}
