import type { GraphDot, GraphEdge } from "../../api/maps";

export interface Placed { dot: GraphDot; x: number; y: number; r: number }

const ITERATIONS = 260;
const SPRING = 70; // rest length of a line
const REPEL = 2600;

/** A stable hash, so the same graph always lays out the same way. */
function seed(text: string) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0) / 4294967295;
}

export const radius = (dot: GraphDot) => (dot.kind === "missing" ? 4 : 5 + Math.min(9, Math.sqrt(dot.links) * 2.2));

/**
 * A force layout like Obsidian's graph: dots push apart, lines pull their ends together, and
 * everything drifts to the middle. Deterministic (seeded by the dots' ids), run to rest once,
 * then scaled into the box.
 */
export function layout(dots: GraphDot[], edges: GraphEdge[], width: number, height: number): Placed[] {
  const n = dots.length;
  if (!n) return [];
  const index = new Map(dots.map((d, i) => [d.id, i]));
  const xs = dots.map((d, i) => Math.cos((i / n) * Math.PI * 2 + seed(d.id)) * (60 + 140 * seed(`${d.id}x`)));
  const ys = dots.map((d, i) => Math.sin((i / n) * Math.PI * 2 + seed(d.id)) * (60 + 140 * seed(`${d.id}y`)));
  const links = edges.map((e) => [index.get(e.source), index.get(e.target)]).filter((p): p is [number, number] => p[0] !== undefined && p[1] !== undefined);
  for (let step = 0; step < ITERATIONS; step++) {
    const heat = 1 - step / ITERATIONS;
    const fx = new Float64Array(n), fy = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let dx = xs[i] - xs[j], dy = ys[i] - ys[j];
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) { dx = seed(`${i}:${j}`) - 0.5; dy = 0.5 - seed(`${j}:${i}`); d2 = 0.01; }
        const f = REPEL / d2;
        const d = Math.sqrt(d2);
        fx[i] += (dx / d) * f; fy[i] += (dy / d) * f;
        fx[j] -= (dx / d) * f; fy[j] -= (dy / d) * f;
      }
    }
    for (const [a, b] of links) {
      const dx = xs[b] - xs[a], dy = ys[b] - ys[a];
      const d = Math.max(Math.sqrt(dx * dx + dy * dy), 0.1);
      const f = (d - SPRING) * 0.06;
      fx[a] += (dx / d) * f; fy[a] += (dy / d) * f;
      fx[b] -= (dx / d) * f; fy[b] -= (dy / d) * f;
    }
    for (let i = 0; i < n; i++) {
      fx[i] -= xs[i] * 0.012; fy[i] -= ys[i] * 0.012;
      const limit = 12 * heat + 0.5;
      xs[i] += Math.max(-limit, Math.min(limit, fx[i]));
      ys[i] += Math.max(-limit, Math.min(limit, fy[i]));
    }
  }
  // Room at the sides for labels, which run wider than their dots.
  const padX = Math.min(80, width * 0.16), padY = 36;
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const scale = Math.min((width - padX * 2) / Math.max(maxX - minX, 1), (height - padY * 2) / Math.max(maxY - minY, 1), 1.6);
  const ox = (width - (maxX - minX) * scale) / 2, oy = (height - (maxY - minY) * scale) / 2;
  return dots.map((dot, i) => ({ dot, x: ox + (xs[i] - minX) * scale, y: oy + (ys[i] - minY) * scale, r: radius(dot) }));
}
