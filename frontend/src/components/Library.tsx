"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useApp } from "@/lib/store";
import type { Graph, Outline } from "@/lib/types";
import { layoutGraph } from "@/features/map/layout";
import { chaptersOf, hueOf } from "@/features/map/chapters";
import { makeSim, settle } from "@/features/map/force";
import { ProfileMenu } from "./ProfileMenu";

/** Seeded constellation for a course cover, as in the mockup: nine points, a few links, one in the pop colour. */
function Cover({ seed }: { seed: number }) {
  const r = { s: seed * 9301 + 49297 };
  const rnd = () => (r.s = (r.s * 9301 + 49297) % 233280) / 233280;
  const pts = Array.from({ length: 9 }, () => [20 + rnd() * 260, 14 + rnd() * 92]);
  const lines = pts.flatMap((p, i) => pts.slice(i + 1).filter(() => rnd() < .22).map(q => [p, q]));
  return (
    <svg viewBox="0 0 300 120" preserveAspectRatio="xMidYMid slice" aria-hidden>
      <defs><pattern id={`ht${seed}`} width="6" height="6" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r="1.1" fill="#ffffff18" /></pattern></defs>
      <rect width="300" height="120" fill={`url(#ht${seed})`} />
      {lines.map(([p, q], i) => <line key={i} x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} stroke="#ffffff55" />)}
      {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={i === 3 ? 5 : 3} fill={i === 3 ? "var(--pop)" : "#ffffffcc"} />)}
    </svg>
  );
}

/** Small preview of a course's prerequisite map: the same force layout as the map tab, with concepts gathered and
 *  coloured by chapter, stretched to fill the cover edge to edge. A concept with an open gap gets a pop ring. */
function GraphCover({ graph, gapIds, outline }: { graph: Graph; gapIds: Set<string>; outline: Outline | null }) {
  // Laid out at the cover's real width, so dots stay round however wide the card is.
  const [W, setW] = useState(300);
  const box = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(120, Math.round(e.contentRect.width * 120 / Math.max(1, e.contentRect.height)))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const H = 120, PAD = 9;
  const g = useMemo(() => {
    const chapterOf = chaptersOf(graph.concepts, outline);
    const layout = layoutGraph(graph.concepts, graph.edges);
    const sim = settle(makeSim(layout, id => chapterOf.get(id)?.id ?? null));
    const xs = sim.pts.map(p => p.x), ys = sim.pts.map(p => p.y);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    // Each axis is fitted on its own, so the graph reaches every edge of the cover.
    const sx = (W - 2 * PAD) / Math.max(1, maxX - minX), sy = (H - 2 * PAD) / Math.max(1, maxY - minY);
    const at = (i: number) => [PAD + (sim.pts[i].x - minX) * sx, PAD + (sim.pts[i].y - minY) * sy];
    const deg = new Map<number, number>();
    for (const [a, b] of sim.links) { deg.set(a, (deg.get(a) ?? 0) + 1); deg.set(b, (deg.get(b) ?? 0) + 1); }
    return {
      pts: sim.ids.map((id, i) => ({ id, p: at(i), r: 1.8 + Math.sqrt(deg.get(i) ?? 0) * .95, hue: hueOf(chapterOf.get(id)) })),
      links: sim.links.map(([a, b]) => [at(a), at(b)]),
    };
  }, [graph, outline, W]);
  return (
    <svg ref={box} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden className="gcover">
      {g.links.map(([p, q], i) => <line key={i} x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} vectorEffect="non-scaling-stroke" />)}
      {g.pts.map(({ id, p, r, hue }) => (
        <g key={id}>
          {gapIds.has(id) && <circle cx={p[0]} cy={p[1]} r={r + 2.4} className="ring" />}
          <circle cx={p[0]} cy={p[1]} r={r} style={hue ? { fill: hue } : undefined} />
        </g>
      ))}
    </svg>
  );
}

type Stats = { pages: number; gaps: number; graph: Graph | null; gapIds: Set<string>; outline: Outline | null };

export function Library() {
  const app = useApp();
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const [stats, setStats] = useState<Record<string, Stats>>({});

  // Page and open-gap counts for each card. The course list carries neither, so each course is asked once.
  useEffect(() => {
    let live = true;
    for (const c of app.courses) {
      if (!c.active_source_version_id) continue;
      Promise.all([api.course(c.id), api.gaps(c.id), api.graph(c.id).catch(() => null), api.outline(c.id).catch(() => null)]).then(([d, g, graph, outline]) => {
        const v = d.versions.find(x => x.id === d.active_source_version_id);
        const open = g.filter(x => x.status !== "rejected_by_student" && x.status !== "remediated");
        const gapIds = new Set(open.map(x => x.concept_id));
        if (live) setStats(m => ({ ...m, [c.id]: { pages: v?.total_pages ?? 0, gaps: open.length, graph: graph && graph.concepts.length ? graph : null, gapIds, outline } }));
      }).catch(() => {});
    }
    return () => { live = false; };
  }, [app.courses]);

  const create = async () => {
    setError(null);
    try { const c = await api.createCourse(title, code); setAdding(false); setTitle(""); setCode(""); await app.openCourse(c.id); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Could not create the course."); }
  };
  const open = async (id: string) => { setOpening(id); try { await app.openCourse(id); } finally { setOpening(null); } };
  const n = app.courses.length;

  return (
    <div className="library">
      <div className="libtop" data-cam="1.4">
        <span className="brand">Mindster</span>
        <ProfileMenu />
      </div>
      <div data-cam="1.25">
        <div className="mono up">Signed in as {app.user?.display_name}</div>
        <h1>Your <i className="serif">courses</i></h1>
        <p className="muted m-0 max-w-[560px]">One course per subject. Upload its PDFs, ask questions answered only from them, and test what an answer rests on.</p>
        <div className="libbar">
          <button className="btn" onClick={() => setAdding(true)}>+ New course</button>
          <span className="flex-1" />
          <span className="mono countpill">{n} course{n === 1 ? "" : "s"}</span>
        </div>
      </div>

      <div className="cgrid">
        {app.courses.map((c, i) => {
          const st = stats[c.id];
          return (
            <button key={c.id} data-cam="1.05" className="course glass" onClick={() => open(c.id)} disabled={!!opening}>
              <div className={`cover ${st?.graph ? "graph" : ""}`}>
                {st?.graph ? <GraphCover graph={st.graph} gapIds={st.gapIds} outline={st.outline} /> : <Cover seed={i + 3} />}
                <span className="glyph">{c.title.trim()[0]?.toUpperCase()}</span>
              </div>
              <div className="body">
                <h3>{c.title}</h3>
                <div className="mono">{c.code}</div>
                <div className="row mt-3 flex-wrap">
                  {!c.active_source_version_id ? <span className="tag planned">no sources yet</span>
                    : st ? <span className="tag working">{st.pages} pages</span> : <span className="tag working">ready</span>}
                  {st && st.gaps > 0 && <span className="tag pop">{st.gaps} gap{st.gaps === 1 ? "" : "s"} saved</span>}
                  {opening === c.id && <span className="mono text-pop">Opening…</span>}
                </div>
              </div>
            </button>
          );
        })}

        {adding ? (
          <form data-cam="1.05" className="course new newform glass" onSubmit={e => { e.preventDefault(); create(); }}>
            <div className="w-full">
              <h3 className="serif !text-[28px] !font-normal">New <i>course</i></h3>
              <div className="muted mb-3 text-[13px]">You&apos;ll upload its PDFs next.</div>
              <input className="inp mb-2" aria-label="Title" placeholder="Title, e.g. Calculus II" value={title} onChange={e => setTitle(e.target.value)} required autoFocus />
              <input className="inp mb-3" aria-label="Code" placeholder="Code, e.g. MATH102" value={code} onChange={e => setCode(e.target.value)} required />
              <div className="row justify-end">
                <button type="button" className="btn ghost" onClick={() => { setAdding(false); setError(null); }}>Cancel</button>
                <button className="btn">Create</button>
              </div>
              {error && <p role="alert" className="mt-2 text-sm text-pop">{error}</p>}
            </div>
          </form>
        ) : (
          <button data-cam="1.05" className="course new glass" onClick={() => setAdding(true)}>
            <div><div className="plus" aria-hidden>+</div><b>New course</b><div className="muted text-xs">Start empty, then upload up to 3 PDFs</div></div>
          </button>
        )}

        <div data-cam="1.05" className="course planned glass">
          <div className="cover" style={{ background: "color-mix(in srgb, var(--ink) 40%, var(--bg))" }}><Cover seed={11} /><span className="glyph">⇄</span></div>
          <div className="body">
            <h3>Connect your LMS <span className="tag planned">Planned</span></h3>
            <div className="muted mt-1.5 text-[12.5px]">Courses and new slides would sync in from your campus LMS every hour. Today you upload PDFs yourself.</div>
          </div>
        </div>
      </div>
    </div>
  );
}
