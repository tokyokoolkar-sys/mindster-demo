// Force-directed positions for the prerequisite map: every pair of concepts pushes apart, every edge pulls its
// two ends toward a rest length, and a weak pull holds the graph near the middle. A faint pull toward each
// concept's prerequisite depth keeps prerequisites drifting left of what needs them. Pure: no DOM, no React.
// Deterministic: it starts from the layered layout, so the same graph always settles the same way.
import type { MapLayout } from "./layout";

export type Pt = { x: number; y: number; vx: number; vy: number };
export type Sim = { ids: string[]; pts: Pt[]; links: [number, number][]; depth: number[]; group: (string | null)[] };

// Pull toward the middle of the node's group (its chapter), so a group gathers into one patch.
const GROUP_K = .018;

const REPEL = 5200, LINK_LEN = 95, LINK_K = .06, GRAVITY = .0035, DEPTH_GAP = 90, DEPTH_K = .004, DAMP = .62, MAX_V = 30;

export function makeSim(layout: MapLayout, groupOf: (id: string) => string | null = () => null): Sim {
  const ids = layout.nodes.map(n => n.id);
  const index = new Map(ids.map((id, i) => [id, i] as const));
  const maxDepth = Math.max(0, ...layout.nodes.map(n => n.depth));
  return {
    ids,
    // Start from the columns, squeezed, so the first frame already reads left to right.
    pts: layout.nodes.map(n => ({ x: (n.depth - maxDepth / 2) * DEPTH_GAP, y: n.y * .55, vx: 0, vy: 0 })),
    links: layout.edges.flatMap(e => {
      const a = index.get(e.from), b = index.get(e.to);
      return a === undefined || b === undefined ? [] : [[a, b] as [number, number]];
    }),
    depth: layout.nodes.map(n => (n.depth - maxDepth / 2) * DEPTH_GAP),
    group: ids.map(groupOf),
  };
}

/** One step of the simulation at strength `alpha` (1 = hot, near 0 = settled). `pinned` holds a dragged node. */
export function step(sim: Sim, alpha: number, pinned: number | null = null): void {
  const { pts, links } = sim;
  const n = pts.length;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const a = pts[i], b = pts[j];
      let dx = b.x - a.x, dy = b.y - a.y;
      let d2 = dx * dx + dy * dy;
      if (d2 < .01) { dx = (i - j) * .1 + .1; dy = .1; d2 = dx * dx + dy * dy; }
      const f = (REPEL * alpha) / d2;
      const d = Math.sqrt(d2);
      const fx = (dx / d) * f, fy = (dy / d) * f;
      a.vx -= fx; a.vy -= fy; b.vx += fx; b.vy += fy;
    }
  }
  for (const [i, j] of links) {
    const a = pts[i], b = pts[j];
    const dx = b.x - a.x, dy = b.y - a.y;
    const d = Math.max(.01, Math.hypot(dx, dy));
    const f = (d - LINK_LEN) * LINK_K * alpha;
    const fx = (dx / d) * f, fy = (dy / d) * f;
    a.vx += fx; a.vy += fy; b.vx -= fx; b.vy -= fy;
  }
  const centre = new Map<string, { x: number; y: number; n: number }>();
  sim.group.forEach((g, i) => {
    if (!g) return;
    const c = centre.get(g) ?? { x: 0, y: 0, n: 0 };
    c.x += pts[i].x; c.y += pts[i].y; c.n++;
    centre.set(g, c);
  });
  for (let i = 0; i < n; i++) {
    const g = sim.group[i], c = g ? centre.get(g) : undefined;
    if (c && c.n > 1) { pts[i].vx += (c.x / c.n - pts[i].x) * GROUP_K * alpha; pts[i].vy += (c.y / c.n - pts[i].y) * GROUP_K * alpha; }
  }
  for (let i = 0; i < n; i++) {
    const p = pts[i];
    p.vx +=(-p.x * GRAVITY + (sim.depth[i] - p.x) * DEPTH_K) * alpha;
    p.vy += -p.y * GRAVITY * alpha;
    if (i === pinned) { p.vx = 0; p.vy = 0; continue; }
    p.vx = Math.max(-MAX_V, Math.min(MAX_V, p.vx * DAMP));
    p.vy = Math.max(-MAX_V, Math.min(MAX_V, p.vy * DAMP));
    p.x += p.vx; p.y += p.vy;
  }
}

/** Put node `i` at (x, y), for dragging. */
export function place(sim: Sim, i: number, x: number, y: number): void {
  const p = sim.pts[i];
  p.x = x; p.y = y; p.vx = 0; p.vy = 0;
}

/** Run the simulation to rest without drawing: for the first frame and for the small preview on a course card. */
export function settle(sim: Sim, steps = 260): Sim {
  for (let t = 0; t < steps; t++) step(sim, Math.max(.05, 1 - t / steps));
  return sim;
}
