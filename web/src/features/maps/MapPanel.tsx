import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactElement } from "react";
import { ApiError, getJob } from "../../api/client";
import {
  acceptBreakdown, acceptMap, adoptStarterMap, breakDown, buildMap, dismissBreakdown, dismissMap, getMap, getMapNode, listMaps, listStarterMaps, setNodeStatus, startLearn,
  type LearningMap, type MadeFrom, type MapNode, type MapNodeDetail, type NodeStatus, type StarterMap,
} from "../../api/maps";
import { navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { MapGraph } from "./MapGraph";
import { TopicNotes } from "./TopicNotes";
import "./maps.css";

const STATUS_LABELS: Record<NodeStatus, string> = { new: "New", learning: "Learning", solid: "Solid", skip: "Skip" };
const MADE_FROM: Record<MadeFrom, { label: string; field: string; placeholder: string; building: string }> = {
  goal: { label: "A goal", field: "What do you want to learn?", placeholder: "e.g. become a frontend developer", building: "Making a map from your goal." },
  question: { label: "A question I couldn't answer", field: "Paste the question", placeholder: "e.g. Why does Kafka need consumer groups?", building: "Making a map of what the question needs." },
  sources: { label: "My sources", field: "Build one from your sources about", placeholder: "e.g. Kafka", building: "Building a map from your sources." },
};
const SKIPPED: Record<string, string> = {
  needs_model: "Making a map from a goal or a question needs a live model, and none is set up (demo mode). No starter map fits it either. Set up a model in Settings, or pick a starter map.",
  not_enough_material: "Your sources don't have enough headings on that subject to make a map. Add a source, or start from a goal instead.",
  rejected: "The model's map didn't pass the checks (a topic needing itself, or a loop). Try again, perhaps with an instruction.",
};
const POLL_MS = 3000;
const POLLS = 40;

/** Where to find a topic's dot on the page, to scroll to it. */
const topicAnchor = (id: string) => `topic-${id}`;

/**
 * A workspace's learning maps (whole-app plan R3, map-from-a-goal plan): topics nested as deep as
 * the subject needs, his status, what the evidence says, Learn mode, Break this down, notes for a
 * topic, and the linked graph. A new map starts from a goal, a missed question, a starter map, or
 * his sources; every map and every breakdown waits for his OK.
 */
export function MapPanel({ workspaceId, focusTopic }: { workspaceId: string; focusTopic?: string | null }) {
  const [maps, setMaps] = useState<LearningMap[] | null>(null);
  const [starters, setStarters] = useState<StarterMap[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [view, setView] = useState<"map" | "graph">("map");
  const [focus, setFocus] = useState<string | null>(focusTopic ?? null);
  useEffect(() => { if (focusTopic) { setFocus(focusTopic); setView("map"); } }, [focusTopic]);
  useEffect(() => {
    let live = true;
    (async () => {
      const found = await listMaps(workspaceId);
      const full = await Promise.all(found.map((m) => getMap(m.id)));
      const seeds = await listStarterMaps();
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
  const openTopic = (id: string) => { setView("map"); setFocus(id); };
  return <section className="today-section map-panel" aria-labelledby="map-heading">
    <div className="card-head">
      <h2 id="map-heading">Learning map</h2>
      {active.length > 0 && <div className="map-view-switch" role="group" aria-label="Show the map as">
        <Button variant={view === "map" ? "primary" : "outline"} aria-pressed={view === "map"} onClick={() => setView("map")}>Topics</Button>
        <Button variant={view === "graph" ? "primary" : "outline"} aria-pressed={view === "graph"} onClick={() => setView("graph")}>Graph</Button>
      </div>}
    </div>
    <Notice notice={error ? { message: error, action: { label: "Retry the map", run: reload } } : null} />
    <Notice tone="info" notice={note ? { message: note } : null} />
    {maps === null && <Loading label="Loading the map…" />}
    {proposed.map((m) => <Proposal key={m.id} map={m} run={run} />)}
    {view === "graph" && active.length > 0 && <MapGraph workspaceId={workspaceId} version={version} onOpenTopic={openTopic} />}
    {view === "map" && active.map((m) => <MapTopics key={m.id} map={m} focus={focus} onChanged={reload} onError={setError} />)}
    {maps !== null && (!active.length && !proposed.length
      ? <NewMap workspaceId={workspaceId} starters={starters} run={run} onBuilt={reload} intro />
      : <details className="map-more"><summary>Make another map</summary><NewMap workspaceId={workspaceId} starters={starters} run={run} onBuilt={reload} /></details>)}
  </section>;
}

function Proposal({ map, run }: { map: LearningMap; run: (action: () => Promise<unknown>, after?: string) => Promise<void> }) {
  const top = map.nodes.filter((n) => !n.parent_id);
  const from = map.origin === "headings" ? ", made from your sources' headings" : map.made_from === "goal" ? ", made from your goal" : map.made_from === "question" ? ", made from your question" : map.origin === "built" ? ", built from your sources" : "";
  return <article className="card map-proposal">
    <h3>Proposed: {map.title}</h3><p>{map.summary}</p>
    <p className="muted">{map.topics} topics{map.levels > 1 ? ` on ${map.levels} levels` : ""}{from}.{map.instruction ? ` Your instruction: “${map.instruction}”.` : ""}</p>
    <ol className="map-preview">{top.slice(0, 10).map((n) => <li key={n.id}>{n.title}{n.children.length > 0 && <span className="muted"> ({n.children.length} under it)</span>}</li>)}{top.length > 10 && <li className="muted">and {top.length - 10} more</li>}</ol>
    <p className="session-actions"><Button variant="primary" onClick={() => void run(() => acceptMap(map.id))}>Use this map</Button><Button variant="outline" onClick={() => void run(() => dismissMap(map.id))}>Not this one</Button></p>
  </article>;
}

function NewMap({ workspaceId, starters, run, onBuilt, intro = false }: { workspaceId: string; starters: StarterMap[]; run: (action: () => Promise<unknown>, after?: string) => Promise<void>; onBuilt: () => void; intro?: boolean }) {
  const [from, setFrom] = useState<MadeFrom>("goal");
  const [subject, setSubject] = useState("");
  const [instruction, setInstruction] = useState("");
  const [building, setBuilding] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<string | null>(null);
  const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const watch = async (jobId: string) => {
    for (let i = 0; i < POLLS && live.current; i++) {
      const job = await getJob(jobId).catch(() => null);
      if (job && (job.state === "succeeded" || job.state === "failed" || job.state === "cancelled")) {
        const skipped = typeof job.result?.skipped === "string" ? job.result.skipped : null;
        setBuilding(null);
        if (job.state !== "succeeded") setOutcome("Making the map failed. Try again.");
        else if (skipped) setOutcome(SKIPPED[skipped] ?? "No map came out of that. Try again.");
        else { setOutcome(null); setSubject(""); setInstruction(""); onBuilt(); }
        return;
      }
      await new Promise((r) => setTimeout(r, POLL_MS));
    }
    if (live.current) setBuilding(null);
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!subject.trim()) return;
    setOutcome(null);
    try {
      const job = await buildMap(workspaceId, subject.trim(), from, instruction.trim());
      setBuilding(`${MADE_FROM[from].building} It shows here as a proposal when it's ready, usually within a minute.`);
      void watch(job.job_id);
    } catch (failure) { setOutcome(failure instanceof ApiError ? failure.message : "That didn't go through. Try again."); }
  };
  const choice = MADE_FROM[from];
  return <div className="map-new">
    {intro && <p>A map lays a subject out the way roadmap.sh does: topics in teaching order, nested as deep as the subject needs. Start from a goal or a question you couldn't answer (no sources needed), a starter map, or your own sources.</p>}
    <form className="map-build" noValidate onSubmit={(e) => void submit(e)}>
      <fieldset className="map-from"><legend>Start from</legend>
        {(Object.keys(MADE_FROM) as MadeFrom[]).map((k) => <label key={k}><input type="radio" name={`made-from-${workspaceId}`} value={k} checked={from === k} onChange={() => setFrom(k)} /> {MADE_FROM[k].label}</label>)}
      </fieldset>
      <Field label={choice.field}>{from === "question"
        ? <textarea value={subject} maxLength={1000} rows={3} onChange={(e) => setSubject(e.target.value)} placeholder={choice.placeholder} />
        : <input value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} placeholder={choice.placeholder} />}</Field>
      <Field label="Extra instruction (optional)"><input value={instruction} maxLength={500} onChange={(e) => setInstruction(e.target.value)} placeholder="e.g. go deep on React, keep CSS short" /></Field>
      <Button type="submit" variant="primary" disabled={!subject.trim() || building !== null}>Make the map</Button>
    </form>
    <Notice tone="info" notice={building ? { message: building } : null} />
    <Notice notice={outcome ? { message: outcome } : null} />
    {starters.length > 0 && <section className="map-starters" aria-labelledby={`map-starters-${workspaceId}`}>
      <h3 id={`map-starters-${workspaceId}`}>Or start from a starter map</h3>
      <div className="map-starter-list">{starters.map((s) => <article key={s.id} className="card map-starter">
        <h4>{s.title}</h4><p>{s.summary}</p>
        <div className="map-starter-footer"><span className="muted">{s.topics} topics</span><Button variant="outline" aria-label={`Propose ${s.title}`} onClick={() => void run(() => adoptStarterMap(workspaceId, s.id))}>Propose map</Button></div>
      </article>)}</div>
    </section>}
  </div>;
}

function MapTopics({ map, focus, onChanged, onError }: { map: LearningMap; focus: string | null; onChanged: () => void; onError: (message: string) => void }) {
  const byId = useMemo(() => new Map(map.nodes.map((n) => [n.id, n])), [map.nodes]);
  const ancestors = (id: string) => { const out: string[] = []; let up = byId.get(id)?.parent_id; while (up && !out.includes(up)) { out.push(up); up = byId.get(up)?.parent_id ?? null; } return out; };
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(map.next ? ancestors(map.next.id) : []));
  const [open, setOpen] = useState<string | null>(null);
  const showTopic = (id: string) => {
    if (!byId.has(id)) return false;
    setExpanded((was) => new Set([...was, ...ancestors(id)]));
    setOpen(id);
    requestAnimationFrame(() => document.getElementById(topicAnchor(id))?.scrollIntoView?.({ block: "center", behavior: "smooth" }));
    return true;
  };
  useEffect(() => { if (focus) showTopic(focus); }, [focus, byId]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = (id: string) => setExpanded((was) => { const next = new Set(was); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const parents = map.nodes.filter((n) => n.children.length > 0);
  const top = map.nodes.filter((n) => !n.parent_id || !byId.has(n.parent_id));
  const row = (n: MapNode) => <TopicRow key={n.id} node={n} byId={byId} next={map.next?.id === n.id} open={open === n.id} expanded={expanded.has(n.id)}
    onToggle={() => setOpen(open === n.id ? null : n.id)} onExpand={() => toggle(n.id)} onShowTopic={showTopic} onChanged={onChanged} onError={onError} row={row} />;
  return <div className="map-topics">
    <div className="card-head"><h3>{map.title}</h3><span className="muted">{map.progress.done} of {map.progress.total} done{map.levels > 1 ? ` · ${map.levels} levels` : ""}</span></div>
    {map.next && <p>Next up: <button type="button" className="link-button" onClick={() => showTopic(map.next!.id)}><strong>{map.next.title}</strong></button>. {map.next.why}</p>}
    {parents.length > 0 && <p className="session-actions"><Button variant="outline" onClick={() => setExpanded(new Set(parents.map((p) => p.id)))}>Expand all</Button><Button variant="outline" onClick={() => setExpanded(new Set())}>Collapse all</Button></p>}
    <ol className="map-nodes">{top.map(row)}</ol>
  </div>;
}

function TopicRow({ node, byId, next, open, expanded, onToggle, onExpand, onShowTopic, onChanged, onError, row }: {
  node: MapNode; byId: Map<string, MapNode>; next: boolean; open: boolean; expanded: boolean;
  onToggle: () => void; onExpand: () => void; onShowTopic: (id: string) => boolean; onChanged: () => void; onError: (message: string) => void; row: (n: MapNode) => ReactElement;
}) {
  const [detail, setDetail] = useState<MapNodeDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (!open) return;
    let live = true;
    getMapNode(node.id).then((d) => { if (live) setDetail(d); }).catch(() => { if (live) setDetail(null); });
    return () => { live = false; };
  }, [open, node.id, refresh]);
  const fail = (failure: unknown, fallback: string) => onError(failure instanceof ApiError ? failure.message : fallback);
  const mark = async (status: NodeStatus) => {
    try { await setNodeStatus(node.id, status); onChanged(); }
    catch (failure) { fail(failure, "Couldn't change the topic."); }
  };
  const learn = async () => {
    setBusy(true);
    try { const s = await startLearn(node.id); navigate(paths.thread(s.workspace_id, s.thread_id)); }
    catch (failure) { fail(failure, "Couldn't open Learn mode."); setBusy(false); }
  };
  const kids = node.children.map((id) => byId.get(id)).filter((n): n is MapNode => Boolean(n));
  return <li id={topicAnchor(node.id)} className={`map-node map-node-${node.status}${next ? " map-node-next" : ""}${kids.length ? " map-node-parent" : ""}`}>
    <div className="map-node-line">
      {kids.length > 0
        ? <button type="button" className="map-caret" aria-expanded={expanded} aria-label={`${expanded ? "Hide" : "Show"} the ${kids.length} topics under ${node.title}`} onClick={onExpand}>{expanded ? "▾" : "▸"}</button>
        : <span className="map-caret-space" aria-hidden="true" />}
      <button type="button" className="map-node-head" aria-expanded={open} onClick={onToggle}>
        <span className="map-node-title">{node.title}</span>
        {node.progress && <span className="muted map-progress">{node.progress.done} of {node.progress.total}</span>}
        <span className={`map-chip map-chip-${node.status}`}>{STATUS_LABELS[node.status]}</span>
        {!kids.length && <span className={`map-evidence map-evidence-${node.evidence.state}`}>{node.evidence.words}</span>}
      </button>
    </div>
    {open && <div className="map-node-body">
      {detail && detail.path.length > 0 && <p className="map-path muted">Part of {detail.path.map((p, i) => <span key={p.id}>{i > 0 && " › "}<button type="button" className="link-button" onClick={() => onShowTopic(p.id)}>{p.title}</button></span>)}</p>}
      <p>{node.why}</p>
      {node.related.length > 0 && <p className="map-related">Related: {node.related.map((r, i) => <span key={r.id}>{i > 0 && ", "}<button type="button" className="link-button" onClick={() => onShowTopic(r.id)}>{r.title}</button></span>)}</p>}
      {node.suggestion && <p className="map-suggestion">The evidence suggests marking it {STATUS_LABELS[node.suggestion].toLowerCase()}. <Button variant="outline" onClick={() => void mark(node.suggestion!)}>Mark {STATUS_LABELS[node.suggestion].toLowerCase()}</Button></p>}
      {node.evidence.recent_mistakes.length > 0 && <p className="muted">Recent mistakes: {node.evidence.recent_mistakes.join("; ")}</p>}
      {detail && detail.linked.length > 0 && <p className="muted">Linked practice: {detail.linked.slice(0, 5).map((l) => l.label).join("; ")}{detail.linked.length > 5 ? ` and ${detail.linked.length - 5} more` : ""}</p>}
      {detail && detail.resources.length > 0 && <p className="muted">Study from: {detail.resources.map((r) => [r.title, r.label].filter(Boolean).join(" / ")).join("; ")}</p>}
      <div className="session-actions">
        <Button variant="primary" busy={busy} onClick={() => void learn()}>Learn this</Button>
        <Field label="Status"><select value={node.status} onChange={(e) => void mark(e.target.value as NodeStatus)}>{(Object.keys(STATUS_LABELS) as NodeStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}</select></Field>
      </div>
      {detail && !kids.length && <BreakDown node={detail} onChanged={() => { setRefresh((v) => v + 1); onChanged(); }} onError={onError} />}
      {detail && <TopicNotes node={detail} onChanged={() => setRefresh((v) => v + 1)} onError={onError} />}
    </div>}
    {kids.length > 0 && expanded && <ol className="map-nodes map-children">{kids.map(row)}</ol>}
  </li>;
}

/** "Break this down": the next level under a topic, proposed for his OK. */
function BreakDown({ node, onChanged, onError }: { node: MapNodeDetail; onChanged: () => void; onError: (message: string) => void }) {
  const [instruction, setInstruction] = useState("");
  const [breakdown, setBreakdown] = useState(node.breakdown);
  const [busy, setBusy] = useState(false);
  useEffect(() => setBreakdown(node.breakdown), [node.breakdown]);
  useEffect(() => {
    if (breakdown?.state !== "building") return;
    const timer = setTimeout(() => { getMapNode(node.id).then((d) => setBreakdown(d.breakdown)).catch(() => undefined); }, POLL_MS);
    return () => clearTimeout(timer);
  }, [breakdown, node.id]);
  const act = async (action: () => Promise<unknown>, after?: () => void) => {
    setBusy(true);
    try { await action(); after?.(); }
    catch (failure) { onError(failure instanceof ApiError ? failure.message : "That didn't go through. Try again."); }
    finally { setBusy(false); }
  };
  if (breakdown?.state === "building") return <p className="map-breakdown muted" role="status">Breaking it down… The topics under it show here for your OK.</p>;
  if (breakdown?.state === "proposed") return <div className="map-breakdown card">
    <h4>Proposed under {node.title}</h4>
    {breakdown.instruction && <p className="muted">Your instruction: “{breakdown.instruction}”.</p>}
    <ol>{breakdown.children.map((c) => <li key={c.key}><strong>{c.title}</strong>: {c.why}</li>)}</ol>
    <p className="session-actions">
      <Button variant="primary" busy={busy} onClick={() => void act(() => acceptBreakdown(breakdown.id), onChanged)}>Add these topics</Button>
      <Button variant="outline" disabled={busy} onClick={() => void act(() => dismissBreakdown(breakdown.id), () => setBreakdown(null))}>Not these</Button>
    </p>
  </div>;
  return <form className="map-build map-breakdown" noValidate onSubmit={(e) => { e.preventDefault(); void act(async () => setBreakdown(await breakDown(node.id, instruction.trim()))); }}>
    {breakdown?.state === "failed" && <p className="field-error">{breakdown.problem}</p>}
    <Field label="Break this down into the topics under it"><input value={instruction} maxLength={500} onChange={(e) => setInstruction(e.target.value)} placeholder="Optional: e.g. only what interviews ask" /></Field>
    <Button type="submit" variant="outline" busy={busy}>Break this down</Button>
  </form>;
}
