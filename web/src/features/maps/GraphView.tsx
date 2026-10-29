import { useEffect, useMemo, useRef, useState } from "react";
import type { EdgeKind, GraphDot, GraphKind, LinkGraph } from "../../api/maps";
import { layout } from "./graphLayout";

const KIND_LABELS: Record<GraphKind, string> = { topic: "Topics", note: "Notes", source: "Sources", missing: "Missing notes" };
const EDGE_LABELS: Record<EdgeKind, string> = {
  parent: "under", needs: "needs", related: "related to", about: "about", mentions: "mentions",
  link: "links to", builds_on: "builds on", cites: "comes from",
};
const SHOW_ALL_LABELS = 28;

/**
 * The linked graph, drawn like Obsidian's: dots for topics, notes and sources, lines for how
 * they connect. Pointing at a dot lights up its neighbours; clicking or pressing Enter opens it.
 */
export function GraphView({ graph, onOpen, height: wanted = 460, small = false, title }: { graph: LinkGraph; onOpen: (dot: GraphDot) => void; height?: number; small?: boolean; title: string }) {
  const [hidden, setHidden] = useState<Set<GraphKind>>(new Set());
  const [hover, setHover] = useState<string | null>(null);
  // Lay out at the box's real width, so labels stay readable on a phone.
  const box = useRef<HTMLElement>(null);
  const [measured, setMeasured] = useState<number | null>(null);
  useEffect(() => {
    const element = box.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setMeasured(Math.round(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, [graph.nodes.length > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  const width = Math.max(300, measured || (small ? 420 : 760));
  const height = width < 560 ? Math.round(Math.max(wanted * 0.8, width * 1.15)) : wanted;
  const dots = useMemo(() => graph.nodes.filter((d) => !hidden.has(d.kind)), [graph.nodes, hidden]);
  const shownIds = useMemo(() => new Set(dots.map((d) => d.id)), [dots]);
  const edges = useMemo(() => graph.edges.filter((e) => shownIds.has(e.source) && shownIds.has(e.target)), [graph.edges, shownIds]);
  const placed = useMemo(() => layout(dots, edges, width, height), [dots, edges, width, height]);
  const at = useMemo(() => new Map(placed.map((p) => [p.dot.id, p])), [placed]);
  const near = useMemo(() => {
    if (!hover) return null;
    const out = new Set([hover]);
    for (const e of edges) { if (e.source === hover) out.add(e.target); if (e.target === hover) out.add(e.source); }
    return out;
  }, [hover, edges]);
  const kinds = (Object.keys(KIND_LABELS) as GraphKind[]).filter((k) => graph.nodes.some((d) => d.kind === k));
  const toggle = (kind: GraphKind) => setHidden((was) => { const next = new Set(was); if (next.has(kind)) next.delete(kind); else next.add(kind); return next; });
  const describe = (dot: GraphDot) => {
    const lines = graph.edges.filter((e) => e.source === dot.id || e.target === dot.id).length;
    const kind = dot.kind === "missing" ? "Missing note" : dot.kind[0].toUpperCase() + dot.kind.slice(1);
    return `${kind}: ${dot.label}${dot.map_title ? `, in ${dot.map_title}` : ""}, ${lines} link${lines === 1 ? "" : "s"}`;
  };
  if (!graph.nodes.length) return <p className="muted">Nothing to draw yet. Accept a map, or make some notes, and they show here.</p>;
  return <figure ref={box} className={`graph-view${small ? " graph-small" : ""}`}>
    {!small && kinds.length > 1 && <div className="graph-filters" role="group" aria-label="Show in the graph">
      {kinds.map((k) => <label key={k} className={`graph-key graph-key-${k}`}><input type="checkbox" checked={!hidden.has(k)} onChange={() => toggle(k)} /> {KIND_LABELS[k]} ({graph.nodes.filter((d) => d.kind === k).length})</label>)}
    </div>}
    <svg viewBox={`0 0 ${width} ${height}`} role="group" aria-label={title} className="graph-svg">
      <g className="graph-edges">
        {edges.map((e) => {
          const a = at.get(e.source), b = at.get(e.target);
          if (!a || !b) return null;
          const lit = near ? near.has(e.source) && near.has(e.target) && (e.source === hover || e.target === hover) : false;
          return <line key={`${e.source}-${e.target}-${e.kind}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={`graph-edge graph-edge-${e.kind}${lit ? " lit" : ""}${near && !lit ? " dim" : ""}`}><title>{`${a.dot.label} ${EDGE_LABELS[e.kind]} ${b.dot.label}`}</title></line>;
        })}
      </g>
      <g className="graph-dots">
        {placed.map((p) => {
          const narrow = width < 560;
          const label = near?.has(p.dot.id) || (small && !narrow) || placed.length <= (narrow ? SHOW_ALL_LABELS / 2 : SHOW_ALL_LABELS) || p.dot.links >= (narrow ? 4 : 3);
          const most = narrow ? 20 : 28;
          const dim = near && !near.has(p.dot.id);
          const open = () => onOpen(p.dot);
          return <g key={p.dot.id} transform={`translate(${p.x} ${p.y})`} className={`graph-dot graph-dot-${p.dot.kind}${p.dot.status ? ` graph-status-${p.dot.status}` : ""}${dim ? " dim" : ""}${graph.focus === p.dot.id ? " focus" : ""}`}
            role="button" tabIndex={0} aria-label={describe(p.dot)}
            onClick={open} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } }}
            onMouseEnter={() => setHover(p.dot.id)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(p.dot.id)} onBlur={() => setHover(null)}>
            <circle r={p.r} />
            {label && <text y={p.r + 12} textAnchor="middle">{p.dot.label.length > most ? `${p.dot.label.slice(0, most - 1)}…` : p.dot.label}</text>}
          </g>;
        })}
      </g>
    </svg>
    {!small && <figcaption className="muted">
      {graph.counts.topics} topics, {graph.counts.notes} notes, {graph.counts.sources} sources{graph.counts.missing ? `, ${graph.counts.missing} missing notes (a [[link]] to a title nothing has yet)` : ""}. Point at a dot to see what it connects to; click it to open it.
    </figcaption>}
  </figure>;
}
