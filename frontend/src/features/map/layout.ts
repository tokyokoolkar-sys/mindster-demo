// Pure layout for the prerequisite map: no DOM, no React. Columns are prerequisite depth; inside a column,
// nodes follow the average y of their prerequisites. Edges run from from_concept_id (prerequisite) to
// to_concept_id (the concept that needs it).
import type { Concept, Edge } from "@/lib/types";

export const COL_WIDTH = 220;
export const ROW_HEIGHT = 96;
export const NODE_R = 24;

export type MapNode = { id: string; name: string; x: number; y: number; depth: number };
export type MapEdge = { id: string; from: string; to: string; unreviewed: boolean };
export type MapLayout = {
  nodes: MapNode[];
  byId: Map<string, MapNode>;
  edges: MapEdge[];
  /** concept id -> ids of its direct prerequisites (rejected and self-loop edges excluded). */
  prereqs: Map<string, string[]>;
};

export function layoutGraph(concepts: Concept[], edges: Edge[]): MapLayout {
  const ids = new Set(concepts.map(c => c.id));
  const live = edges.filter(e =>
    e.review_status !== "rejected" && e.from_concept_id !== e.to_concept_id &&
    ids.has(e.from_concept_id) && ids.has(e.to_concept_id));

  const prereqs = new Map<string, string[]>();
  for (const e of live) prereqs.set(e.to_concept_id, [...(prereqs.get(e.to_concept_id) ?? []), e.from_concept_id]);

  // Depth: 0 with no prerequisites, else 1 + the deepest prerequisite. A node revisited on the current path
  // (a cycle) counts as depth 0.
  const depthOf = new Map<string, number>();
  const visiting = new Set<string>();
  const depth = (id: string): number => {
    const known = depthOf.get(id);
    if (known !== undefined) return known;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    let d = 0;
    for (const p of prereqs.get(id) ?? []) d = Math.max(d, 1 + depth(p));
    visiting.delete(id);
    depthOf.set(id, d);
    return d;
  };

  // Name order is the base order inside each column.
  const byName = [...concepts].sort((a, b) => a.name.localeCompare(b.name));
  const columns = new Map<number, Concept[]>();
  for (const c of byName) {
    const d = depth(c.id);
    columns.set(d, [...(columns.get(d) ?? []), c]);
  }

  const yOf = new Map<string, number>();
  const nodes: MapNode[] = [];
  for (const d of [...columns.keys()].sort((a, b) => a - b)) {
    const col = columns.get(d) ?? [];
    // Barycentre: average y of prerequisites already placed (earlier columns). No placed prerequisite
    // (only possible inside a cycle) sorts last, keeping name order.
    const keyed = col.map(c => {
      const ys = (prereqs.get(c.id) ?? []).map(p => yOf.get(p)).filter((y): y is number => y !== undefined);
      return { c, bary: ys.length ? ys.reduce((s, y) => s + y, 0) / ys.length : null };
    });
    keyed.sort((p, q) => {
      if (p.bary === null || q.bary === null) return (p.bary === null ? 1 : 0) - (q.bary === null ? 1 : 0);
      return p.bary - q.bary;
    });
    const n = keyed.length;
    keyed.forEach(({ c }, i) => {
      const y = (i - (n - 1) / 2) * ROW_HEIGHT;
      yOf.set(c.id, y);
      nodes.push({ id: c.id, name: c.name, x: d * COL_WIDTH, y, depth: d });
    });
  }

  return {
    nodes,
    byId: new Map(nodes.map(n => [n.id, n] as const)),
    edges: live.map(e => ({ id: e.id, from: e.from_concept_id, to: e.to_concept_id, unreviewed: e.review_status !== "approved" })),
    prereqs,
  };
}

/** Box around all nodes, including the circle and the name label, in layout units. */
export function nodeBounds(nodes: MapNode[]) {
  if (nodes.length === 0) return null;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const n of nodes) {
    const half = Math.max(NODE_R, n.name.length * 3.5);
    minX = Math.min(minX, n.x - half);
    maxX = Math.max(maxX, n.x + half);
    minY = Math.min(minY, n.y - NODE_R - 14);
    maxY = Math.max(maxY, n.y + NODE_R + 30);
  }
  return { minX, maxX, minY, maxY };
}
