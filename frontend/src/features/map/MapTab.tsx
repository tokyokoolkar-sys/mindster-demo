"use client";
// Prerequisite map as a graph view: concepts are dots sized by how many links they have, placed by a force layout
// (see force.ts). Hover a dot to light it and its neighbours; drag a dot and the rest settle around it; pan and
// zoom the view; labels fade in as you zoom. Selecting a concept lights its prerequisite chain (or a path from
// app.highlight) and opens its card.
import { useEffect, useMemo, useState, useRef, type PointerEvent as ReactPointerEvent } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/store";
import type { Concept, Gap, Outline, Problem } from "@/lib/types";
import { chaptersOf, hueOf, HUES } from "./chapters";
import { layoutGraph, type MapLayout, type MapNode } from "./layout";
import { makeSim, place, settle, step } from "./force";
import { Legend, NodeCard } from "./MapCard";

type View = { cx: number; cy: number; k: number };
type Size = { w: number; h: number };
type Glide = { from: View; to: View };
type Selection = { conceptId: string | null; path: string[] };
type GapState = "open" | "fixed";
type Drag =
  | { kind: "pan"; x: number; y: number; cx: number; cy: number; k: number; moved: boolean }
  | { kind: "node"; i: number; id: string; x: number; y: number; px: number; py: number; k: number; moved: boolean };

const MIN_K = 0.4, MAX_K = 3, FIT_MAX_K = 1.05, LOCAL_FIT_MAX_K = 1.9, MARGIN = 50, GLIDE_MS = 500, DRAG_SLOP = 4, ZOOM_STEP = 1.1;
// Links sit in the background until a concept is in focus.
const EDGE = "color-mix(in srgb, var(--ink) 13%, transparent)";
const EDGE_NEAR = "color-mix(in srgb, var(--ink) 30%, transparent)";
// At overview zoom only the most linked concepts keep their label.
const HUB_LABELS = 6;
const DEFAULT_SIZE: Size = { w: 800, h: 600 };
// Labels start to show at this zoom and are fully shown one step later (hovered and lit ones always show).
const LABEL_FROM_K = 1.25, LABEL_FULL_K = 1.7;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const reducedMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const lerpView = (a: View, b: View, t: number): View => ({ cx: a.cx + (b.cx - a.cx) * t, cy: a.cy + (b.cy - a.cy) * t, k: a.k + (b.k - a.k) * t });
const radiusOf = (degree: number) => 4.5 + Math.sqrt(degree) * 2.6;

function fitView(nodes: MapNode[], size: Size, maxK = FIT_MAX_K): View {
  if (nodes.length === 0) return { cx: 0, cy: 0, k: 1 };
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const n of nodes) { minX = Math.min(minX, n.x - 40); maxX = Math.max(maxX, n.x + 40); minY = Math.min(minY, n.y - 16); maxY = Math.max(maxY, n.y + 26); }
  // Capped: the whole graph shows small and airy, like a map; a local view of a few concepts may come closer.
  const k = clamp(Math.min((size.w - 2 * MARGIN) / (maxX - minX), (size.h - 2 * MARGIN) / (maxY - minY)), MIN_K, maxK);
  return { cx: (minX + maxX) / 2, cy: (minY + maxY) / 2, k };
}

function gapStates(gaps: Gap[]): Map<string, GapState> {
  const open = new Set<string>(), fixed = new Set<string>();
  for (const g of gaps) {
    if (g.status === "tentative" || g.status === "confirmed_by_student") open.add(g.concept_id);
    else if (g.status === "remediated") fixed.add(g.concept_id);
  }
  const out = new Map<string, GapState>();
  for (const id of fixed) if (!open.has(id)) out.set(id, "fixed");
  for (const id of open) out.set(id, "open");
  return out;
}

export function MapTab() {
  const app = useApp();
  const graph = app.graph;
  const full = useMemo(() => layoutGraph(graph?.concepts ?? [], graph?.edges ?? []), [graph]);
  const conceptById = useMemo(() => new Map<string, Concept>((graph?.concepts ?? []).map(c => [c.id, c])), [graph]);
  const gapState = useMemo(() => gapStates(app.gaps), [app.gaps]);

  // Size and label priority come from the whole graph, so a concept looks the same in the local view.
  const degree = useMemo(() => {
    const d = new Map<string, number>();
    for (const e of full.edges) { d.set(e.from, (d.get(e.from) ?? 0) + 1); d.set(e.to, (d.get(e.to) ?? 0) + 1); }
    return d;
  }, [full]);
  const hubs = useMemo(() => new Set([...degree.entries()].sort((a, b) => b[1] - a[1]).slice(0, HUB_LABELS).map(([id]) => id)), [degree]);

  // Chapters from the course outline: each concept takes the chapter whose pages hold it.
  const courseId = app.course?.id ?? null;
  const [outline, setOutline] = useState<Outline | null>(null);
  useEffect(() => {
    if (!courseId) return;
    let live = true;
    api.outline(courseId).then(o => { if (live) setOutline(o); }).catch(() => {});
    return () => { live = false; };
  }, [courseId]);
  const chapterOf = useMemo(() => chaptersOf(graph?.concepts ?? [], outline), [graph, outline]);
  const hue = (id: string) => hueOf(chapterOf.get(id)) ?? "var(--soft)";

  // Local view: one concept and everything within `hops` links of it (either direction). Default centre: a concept
  // with an open gap, else the most linked one. Clicking a concept in the local view moves the centre to it.
  // "chapter": only the concepts of `chapterFilter`, picked from the chapter key.
  const [scope, setScope] = useState<"local" | "all" | "chapter">("local");
  const [chapterFilter, setChapterFilter] = useState<string | null>(null);
  const [hops, setHops] = useState(1);
  const [centre, setCentre] = useState<string | null>(app.highlight.conceptId);
  const fallbackCentre = [...gapState.entries()].find(([, s]) => s === "open")?.[0] ?? [...hubs][0] ?? null;
  const focusId = centre && full.byId.has(centre) ? centre : fallbackCentre;
  const visible = useMemo(() => {
    if (scope === "chapter") return new Set([...chapterOf.entries()].filter(([, ch]) => ch.id === chapterFilter).map(([id]) => id));
    if (scope === "all" || !focusId) return null;
    const near = new Map<string, string[]>();
    for (const e of full.edges) { near.set(e.from, [...(near.get(e.from) ?? []), e.to]); near.set(e.to, [...(near.get(e.to) ?? []), e.from]); }
    const seen = new Set([focusId]);
    let ring = [focusId];
    for (let h = 0; h < hops; h++) {
      ring = ring.flatMap(id => near.get(id) ?? []).filter(id => !seen.has(id));
      ring.forEach(id => seen.add(id));
    }
    return seen;
  }, [scope, focusId, hops, full, chapterOf, chapterFilter]);
  const base = useMemo(() => {
    if (!visible) return full;
    return layoutGraph((graph?.concepts ?? []).filter(c => visible.has(c.id)),
      (graph?.edges ?? []).filter(e => visible.has(e.from_concept_id) && visible.has(e.to_concept_id)));
  }, [full, visible, graph]);

  // The simulation runs to rest once per graph; dragging a dot heats it again for a moment.
  // Chapters gather into patches in the whole-graph view (they arrive with the outline, which re-settles once).
  const sim = useMemo(() => settle(makeSim(base, id => chapterOf.get(id)?.id ?? null)), [base, chapterOf]);
  const [, setTick] = useState(0);
  const heat = useRef(0);
  const [running, setRunning] = useState(false);

  const layout: MapLayout = (() => {
    const nodes = base.nodes.map((n, i) => ({ ...n, x: sim.pts[i].x, y: sim.pts[i].y }));
    return { ...base, nodes, byId: new Map(nodes.map(n => [n.id, n] as const)) };
  })();
  const neighbours = useMemo(() => {
    const m = new Map<string, Set<string>>();
    for (const e of base.edges) {
      if (!m.has(e.from)) m.set(e.from, new Set());
      if (!m.has(e.to)) m.set(e.to, new Set());
      m.get(e.from)!.add(e.to); m.get(e.to)!.add(e.from);
    }
    return m;
  }, [base]);

  const [seenHl, setSeenHl] = useState(app.highlight);
  const [sel, setSel] = useState<Selection>(app.highlight);
  const [cardId, setCardId] = useState<string | null>(app.highlight.conceptId);
  const [size, setSize] = useState<Size | null>(null);
  const [pendingCentre, setPendingCentre] = useState<string | null>(app.highlight.conceptId);
  const [view, setView] = useState<View | null>(null);
  const [glide, setGlide] = useState<Glide | null>(null);
  const [problems, setProblems] = useState<Problem[] | null>(null);
  const [problemError, setProblemError] = useState<string | null>(null);
  const [hot, setHot] = useState<string | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<Drag | null>(null);

  const dims = size ?? DEFAULT_SIZE;
  // The fit is taken from the settled layout, not every frame, so dragging a dot does not move the camera.
  const autoFit = useMemo(() => fitView(base.nodes.map((n, i) => ({ ...n, x: sim.pts[i].x, y: sim.pts[i].y })), dims, scope === "all" ? FIT_MAX_K : LOCAL_FIT_MAX_K), [base, sim, dims, scope]);
  const shown = view ?? autoFit;

  const glideTo = (to: View) => {
    if (reducedMotion()) { setGlide(null); setView(to); return; }
    setGlide({ from: shown, to });
  };

  if (app.highlight !== seenHl) {
    setSeenHl(app.highlight);
    setSel(app.highlight);
    setCardId(app.highlight.conceptId);
    // A highlighted concept becomes the local centre; a path can reach past the local view, so it shows all.
    if (app.highlight.conceptId) setCentre(app.highlight.conceptId);
    if (app.highlight.path.length >= 2) setScope("all");
    setView(null);
    const n = app.highlight.conceptId ? layout.byId.get(app.highlight.conceptId) : undefined;
    if (n) glideTo({ cx: n.x, cy: n.y, k: Math.max(shown.k, 1.2) });
  }
  if (pendingCentre !== null && size !== null) {
    setPendingCentre(null);
    const n = layout.byId.get(pendingCentre);
    if (n) glideTo({ cx: n.x, cy: n.y, k: Math.max(shown.k, 1.2) });
  }

  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!glide) return;
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = clamp((now - start) / GLIDE_MS, 0, 1);
      setView(lerpView(glide.from, glide.to, 1 - (1 - t) ** 3));
      if (t < 1) frame = requestAnimationFrame(tick);
      else setGlide(null);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [glide]);

  // Live physics while a dot is dragged and for a moment after, until the graph cools.
  useEffect(() => {
    if (!running) return;
    let frame = 0;
    const tick = () => {
      const d = dragRef.current;
      const pinned = d?.kind === "node" ? d.i : null;
      step(sim, heat.current, pinned);
      heat.current *= pinned === null ? .96 : 1;
      setTick(t => t + 1);
      if (pinned === null && heat.current < .02) { setRunning(false); return; }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [running, sim]);

  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if ((e.target as Element).closest("[data-overlay]")) return;
      e.preventDefault();
      const r = el.getBoundingClientRect();
      const px = e.clientX - r.left - dims.w / 2;
      const py = e.clientY - r.top - dims.h / 2;
      const factor = e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
      setGlide(null);
      setView(prev => {
        const b = prev ?? autoFit;
        const k = clamp(b.k * factor, MIN_K, MAX_K);
        return { cx: b.cx + px / b.k - px / k, cy: b.cy + py / b.k - py / k, k };
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [autoFit, dims]);

  const cardOpen = cardId !== null;
  useEffect(() => {
    if (!cardOpen || !courseId || problems !== null || problemError !== null) return;
    let live = true;
    api.problems(courseId)
      .then(list => { if (live) setProblems(list); })
      .catch(err => { if (live) setProblemError(err instanceof Error ? err.message : "Could not load questions."); });
    return () => { live = false; };
  }, [cardOpen, courseId, problems, problemError]);

  useEffect(() => {
    if (!cardOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setCardId(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cardOpen]);

  const root = sel.conceptId && layout.byId.has(sel.conceptId) ? sel.conceptId : null;
  const pathActive = sel.path.length >= 2;

  const chain = useMemo(() => {
    const ids = new Set<string>();
    if (!root) return ids;
    const stack = [root];
    while (stack.length) {
      const id = stack.pop()!;
      if (ids.has(id)) continue;
      ids.add(id);
      stack.push(...(base.prereqs.get(id) ?? []));
    }
    return ids;
  }, [base, root]);

  const lit = useMemo(() => {
    const edgeIds = new Set<string>();
    const numbers = new Map<string, number>();
    if (sel.path.length >= 2) {
      sel.path.slice(1).forEach((id, i) => {
        const a = sel.path[i];
        const e = base.edges.find(x => (x.from === a && x.to === id) || (x.from === id && x.to === a));
        if (e) { edgeIds.add(e.id); numbers.set(e.id, i + 1); }
      });
    } else if (root) {
      for (const e of base.edges) if (chain.has(e.to)) edgeIds.add(e.id);
    }
    return { edgeIds, numbers };
  }, [base, sel.path, root, chain]);

  const litNodes = useMemo(() => (pathActive ? new Set([...sel.path, ...(root ? [root] : [])]) : chain), [pathActive, sel.path, root, chain]);

  // Focus: hovering wins over the selection, so you can explore around a selected chain.
  const hotSet = hot ? new Set([hot, ...(neighbours.get(hot) ?? [])]) : null;
  const focus = hotSet ?? (root || pathActive ? litNodes : null);

  const cardConcept = cardId ? conceptById.get(cardId) ?? null : null;
  const cardNeeds = cardConcept
    ? (base.prereqs.get(cardConcept.id) ?? []).map(id => conceptById.get(id)).filter((c): c is Concept => c !== undefined)
    : [];
  const cardProblem = cardConcept ? problems?.find(p => !p.is_practice && p.target_concept_id === cardConcept.id) ?? null : null;

  const selectNode = (id: string) => {
    setSel({ conceptId: id, path: [] }); setCardId(id);
    if (scope === "local" && id !== focusId) { setCentre(id); setGlide(null); setView(null); }
  };
  const setScopeTo = (s: "local" | "all") => { setScope(s); setChapterFilter(null); setGlide(null); setView(null); };
  // Picking the chapter already shown goes back to the whole graph.
  const showChapter = (id: string) => {
    if (scope === "chapter" && chapterFilter === id) { setScopeTo("all"); return; }
    setScope("chapter"); setChapterFilter(id); setGlide(null); setView(null);
  };
  const setHopsTo = (h: number) => { setHops(h); setGlide(null); setView(null); };
  const clearSelection = () => { setSel({ conceptId: null, path: [] }); setCardId(null); };
  const centreOn = (n: MapNode) => glideTo({ cx: n.x, cy: n.y, k: Math.max(shown.k, 1.2) });

  const onPointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    setGlide(null);
    const nodeEl = (e.target as Element).closest("[data-node]");
    const id = nodeEl?.getAttribute("data-node");
    if (id) {
      const i = sim.ids.indexOf(id);
      dragRef.current = { kind: "node", i, id, x: e.clientX, y: e.clientY, px: sim.pts[i].x, py: sim.pts[i].y, k: shown.k, moved: false };
    } else {
      dragRef.current = { kind: "pan", x: e.clientX, y: e.clientY, cx: shown.cx, cy: shown.cy, k: shown.k, moved: false };
    }
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < DRAG_SLOP) return;
    d.moved = true;
    if (d.kind === "pan") { setView({ cx: d.cx - dx / d.k, cy: d.cy - dy / d.k, k: d.k }); return; }
    place(sim, d.i, d.px + dx / d.k, d.py + dy / d.k);
    heat.current = Math.max(heat.current, .35);
    if (!running) setRunning(true);
  };
  const onPointerUp = () => {
    const d = dragRef.current;
    dragRef.current = null;
    if (!d || d.moved) return;
    if (d.kind === "node") selectNode(d.id);
    else clearSelection();
  };

  const viewBox = `${shown.cx - dims.w / 2 / shown.k} ${shown.cy - dims.h / 2 / shown.k} ${dims.w / shown.k} ${dims.h / shown.k}`;
  // One halo per chapter: centred on its concepts, wide enough to cover them.
  const halos = (() => {
    const groups = new Map<string, MapNode[]>();
    for (const n of layout.nodes) { const ch = chapterOf.get(n.id); if (ch) groups.set(ch.id, [...(groups.get(ch.id) ?? []), n]); }
    return [...groups.entries()].map(([id, ns]) => {
      const x = ns.reduce((s, n) => s + n.x, 0) / ns.length, y = ns.reduce((s, n) => s + n.y, 0) / ns.length;
      // The average spread, not the farthest concept, so one stray concept does not blow the halo up.
      const r = ns.reduce((s, n) => s + Math.hypot(n.x - x, n.y - y), 0) / ns.length + 30;
      return { id, x, y, r, hue: hue(ns[0].id) };
    });
  })();
  const labelBase = clamp((shown.k - LABEL_FROM_K) / (LABEL_FULL_K - LABEL_FROM_K), 0, 1);
  // Labels keep the same size on screen at any zoom.
  const fontSize = 10.5 / shown.k;

  return (
    <div ref={boxRef} className="gview relative h-full w-full overflow-hidden">
      {layout.nodes.length === 0 ? <p className="p-8 text-soft">No concepts yet.</p> : <>
      <svg width="100%" height="100%" viewBox={viewBox}
        className="block cursor-grab touch-none select-none active:cursor-grabbing"
        onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
        <defs>
          <marker id="map-arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M0,1 L10,5 L0,9 z" style={{ fill: EDGE }} />
          </marker>
          <marker id="map-arrow-hot" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M0,1 L10,5 L0,9 z" style={{ fill: "var(--pop)" }} />
          </marker>
          <filter id="halo-blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="18" /></filter>
        </defs>

        {/* A soft halo behind each chapter's concepts, so the whole graph reads as a few groups. */}
        {scope === "all" && halos.map(h => (
          <circle key={h.id} cx={h.x} cy={h.y} r={h.r} filter="url(#halo-blur)" style={{ fill: h.hue, opacity: focus ? .04 : .11, transition: "opacity .2s" }} />
        ))}

        {layout.edges.map(e => {
          const a = layout.byId.get(e.from), b = layout.byId.get(e.to);
          if (!a || !b) return null;
          const ra = radiusOf(degree.get(a.id) ?? 0), rb = radiusOf(degree.get(b.id) ?? 0) + 2;
          const dx = b.x - a.x, dy = b.y - a.y, len = Math.max(1, Math.hypot(dx, dy));
          const ux = dx / len, uy = dy / len;
          const near = hotSet ? hotSet.has(e.from) && hotSet.has(e.to) && (e.from === hot || e.to === hot) : false;
          const isLit = near || (!hotSet && lit.edgeIds.has(e.id));
          const dim = focus !== null && !isLit;
          // In the local view, the centre's own links are a step stronger than the links further out.
          const touchesCentre = scope === "local" && (e.from === focusId || e.to === focusId);
          return (
            <line key={e.id} x1={a.x + ux * ra} y1={a.y + uy * ra} x2={b.x - ux * rb} y2={b.y - uy * rb}
              style={{ stroke: isLit ? "var(--pop)" : touchesCentre ? EDGE_NEAR : EDGE, transition: "opacity .2s" }}
              strokeWidth={(isLit ? 1.6 : 1) / Math.max(.8, shown.k * .8)}
              strokeDasharray={e.unreviewed && !isLit ? "3 4" : undefined}
              opacity={dim ? .12 : 1}
              markerEnd={isLit ? "url(#map-arrow-hot)" : "url(#map-arrow)"} />
          );
        })}

        {!hotSet && layout.edges.map(e => {
          const num = lit.numbers.get(e.id);
          const a = layout.byId.get(e.from), b = layout.byId.get(e.to);
          if (num === undefined || !a || !b) return null;
          return (
            <text key={`${e.id}-n`} x={(a.x + b.x) / 2} y={(a.y + b.y) / 2} textAnchor="middle" dominantBaseline="central" paintOrder="stroke"
              style={{ fill: "var(--pop)", stroke: "var(--bg)", strokeWidth: 3, fontSize: 10, fontWeight: 600 }}>{num}</text>
          );
        })}

        {layout.nodes.map(n => {
          const r = radiusOf(degree.get(n.id) ?? 0);
          const state = gapState.get(n.id);
          const inFocus = focus === null || focus.has(n.id);
          const strong = n.id === hot || n.id === root;
          const isCentre = scope === "local" && n.id === focusId;
          // The local view is small enough to label everything; the whole graph labels only its hubs until you zoom.
          const labelOpacity = !inFocus ? .1
            : strong || isCentre || (focus !== null && focus.has(n.id)) ? 1
            : scope !== "all" ? .85
            : hubs.has(n.id) ? .85 : labelBase * .8;
          return (
            <g key={n.id} data-node={n.id} transform={`translate(${n.x} ${n.y})`} tabIndex={0} role="button" aria-label={n.name}
              className="gnode" style={{ opacity: inFocus ? 1 : .18 }}
              onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectNode(n.id); } }}
              onPointerEnter={() => setHot(n.id)} onPointerLeave={() => setHot(h => (h === n.id ? null : h))}
              onFocus={() => setHot(n.id)} onBlur={() => setHot(h => (h === n.id ? null : h))}>
              <circle r={r + 10} fill="transparent" />
              {(state || strong) && <circle r={r + 3.5} fill="none" strokeWidth={1.6}
                style={{ stroke: state === "fixed" ? "var(--ok)" : "var(--pop)", opacity: state ? 1 : .6 }} />}
              {isCentre && !state && !strong && <circle r={r + 3.5} fill="none" strokeWidth={1.4} style={{ stroke: hue(n.id) }} />}
              <circle r={r} style={{ fill: strong ? "var(--pop)" : hue(n.id), opacity: strong ? 1 : .9 }} />
              <text y={r + 3 / shown.k + fontSize} textAnchor="middle" style={{ fill: "var(--ink)", fontSize, fontWeight: isCentre ? 600 : 400, opacity: labelOpacity, transition: "opacity .2s" }}>
                {n.name}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="gctl glass" data-overlay>
        <div className="seg" role="group" aria-label="Show">
          <button aria-pressed={scope === "local"} onClick={() => setScopeTo("local")}>Local</button>
          <button aria-pressed={scope === "all"} onClick={() => setScopeTo("all")}>All {full.nodes.length}</button>
        </div>
        {scope === "local" && (
          <div className="seg" role="group" aria-label="Depth">
            {[1, 2].map(h => <button key={h} aria-pressed={hops === h} onClick={() => setHopsTo(h)}>{h} step{h > 1 ? "s" : ""}</button>)}
          </div>
        )}
        {scope === "local" && focusId && <span className="mono">around {conceptById.get(focusId)?.name}</span>}
      </div>
      <button className="btn ghost sm absolute top-4 right-4" data-overlay onClick={() => glideTo(autoFit)}>Fit</button>
      {outline && outline.chapters.length > 0 && !cardConcept && (
        <div className="chlegend glass" data-overlay role="group" aria-label="Show one chapter">
          <span className="label">Chapters</span>
          {outline.chapters.filter(ch => [...chapterOf.values()].includes(ch)).map(ch => {
            const on = scope === "chapter" && chapterFilter === ch.id;
            return (
              <button key={ch.id} aria-pressed={on} className={scope === "chapter" && !on ? "off" : undefined} onClick={() => showChapter(ch.id)}>
                <i style={{ background: HUES[(ch.number - 1) % HUES.length] }} />Ch {ch.number} {ch.title}
              </button>
            );
          })}
        </div>
      )}
      <Legend />

      {cardConcept && (
        <NodeCard concept={cardConcept} needs={cardNeeds} problem={cardProblem}
          loading={problems === null && problemError === null} problemError={problemError}
          onNeed={id => { selectNode(id); const n = layout.byId.get(id); if (n) centreOn(n); }}
          onRead={page => app.openPage(page)}
          onTest={problemId => app.startTrace(problemId)} />
      )}
      </>}
    </div>
  );
}
