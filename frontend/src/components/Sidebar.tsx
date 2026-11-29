"use client";
// The course outline: chapters with their materials, each marked by where it came from (blue dot: official LMS,
// green: your notes, orange: another source, yellow: new), ↻ for an LMS item kept in sync, and the course's
// concepts nested under the chapter whose pages hold them. Below: Sources and Gap notes. A course without
// chapters (one you made yourself) shows its PDFs and a flat concept list instead.
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useApp, type Tab } from "@/lib/store";
import type { Chapter, Concept, Material, Outline } from "@/lib/types";
import { ProfileMenu } from "./ProfileMenu";

const svg = { width: 15, height: 15, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor", strokeWidth: 1.4, strokeLinecap: "round", strokeLinejoin: "round" } as const;
const Icon = ({ kind }: { kind: Material["kind"] | "home" | "map" | "trace" | "gap" }) => {
  switch (kind) {
    case "slides": return <svg {...svg}><rect x="2" y="3" width="12" height="8" rx="1.2" /><path d="M6 14h4M8 11v3" /></svg>;
    case "pack": return <svg {...svg}><path d="M8 2l1.4 3.6L13 7l-3.6 1.4L8 12l-1.4-3.6L3 7l3.6-1.4z" /></svg>;
    case "assignment": return <svg {...svg}><rect x="3" y="2" width="10" height="12" rx="1.2" /><path d="M6 6l1.2 1.2L10 4.6M6 10h4" /></svg>;
    case "home": return <svg {...svg}><path d="M2.5 7.5L8 3l5.5 4.5V13h-11z" /></svg>;
    case "map": return <svg {...svg}><circle cx="4" cy="4" r="1.6" /><circle cx="12" cy="6" r="1.6" /><circle cx="6" cy="12" r="1.6" /><path d="M5.4 4.6l5.2 1M5.6 10.6L11 7.2" /></svg>;
    case "trace": return <svg {...svg}><circle cx="8" cy="8" r="5.5" /><circle cx="8" cy="8" r="2" /></svg>;
    case "gap": return <svg {...svg}><path d="M4 2.5h8v11L8 11l-4 2.5z" /></svg>;
    default: return <svg {...svg}><path d="M4 2h5.5L12 4.5V14H4z" /><path d="M6 7.5h4M6 10h4" /></svg>;
  }
};
const Sync = () => <svg {...svg} width={12} height={12} aria-label="kept in sync with the LMS"><path d="M13 8a5 5 0 0 1-8.6 3.5M3 8a5 5 0 0 1 8.6-3.5" /><path d="M11.8 1.8v2.8H9M4.2 14.2v-2.8H7" /></svg>;

const ORIGIN = { lms: "official LMS", mine: "your notes", other: "other source" } as const;

function ago(t: number, now: number) {
  const m = Math.floor((now - t) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : `${Math.floor(m / 60)} h ago`;
}

export function Sidebar() {
  const app = useApp();
  const course = app.course!;
  const [outline, setOutline] = useState<Outline | null>(null);
  const [checked, setChecked] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());
  const [checking, setChecking] = useState(false);

  const load = useCallback(() => api.outline(course.id).then(setOutline), [course.id]);
  useEffect(() => { load().catch(() => setOutline({ chapters: [], unfiled: [] })); }, [load]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 30000); return () => clearInterval(t); }, []);
  const checkNow = async () => {
    setChecking(true);
    try { await load(); setChecked(Date.now()); setNow(Date.now()); } catch { /* keep the last outline */ } finally { setChecking(false); }
  };

  const open = new Set(app.gaps.filter(g => g.status !== "rejected_by_student" && g.status !== "remediated").map(g => g.concept_id));
  const passed = new Set(app.gaps.filter(g => g.status === "remediated").map(g => g.concept_id));
  const concepts = [...(app.graph?.concepts ?? [])].sort((a, b) => (a.page ?? 99) - (b.page ?? 99));
  const pendingReview = course.versions.some(v => v.status === "needs_formula_review");
  const chapters = outline?.chapters ?? [];
  const inChapter = (ch: Chapter) => ch.page_from == null ? [] : concepts.filter(c => c.page != null && c.page >= ch.page_from! && c.page <= (ch.page_to ?? ch.page_from!));
  const placed = new Set(chapters.flatMap(ch => inChapter(ch).map(c => c.id)));
  const loose = concepts.filter(c => !placed.has(c.id));
  const hasLms = [...chapters.flatMap(c => c.materials), ...(outline?.unfiled ?? [])].some(m => m.origin === "lms");

  const tab = (t: Tab, kind: Parameters<typeof Icon>[0]["kind"], label: string, right?: React.ReactNode) => (
    <button className={`ti ${app.tab === t ? "on" : ""}`} onClick={() => app.openTab(t)} aria-current={app.tab === t ? "page" : undefined}>
      <span className="ic" aria-hidden><Icon kind={kind} /></span><span className="nm">{label}</span>{right && <span className="r">{right}</span>}
    </button>
  );

  const concept = (c: Concept) => (
    <button key={c.id} className="ti sub" onClick={() => app.highlightConcept(c.id)}>
      <span className={`dot ${open.has(c.id) ? "gap" : passed.has(c.id) ? "pass" : ""}`} aria-hidden />
      <span className="nm">{c.name}</span>
      {open.has(c.id) && <span className="sr-only">(saved gap)</span>}
    </button>
  );

  const material = (m: Material, chConcepts: Concept[] = []) => {
    const isPack = m.kind === "pack";
    const pct = chConcepts.length ? Math.round(100 * chConcepts.filter(c => passed.has(c.id)).length / chConcepts.length) : 0;
    return (
      <button key={m.id} className="ti" title={`${m.title} · ${ORIGIN[m.origin]}${m.is_demo ? " · demo item" : ""}`}
        onClick={() => isPack ? app.openTab("planned-pack") : app.openPage(m.page_from ?? 1)}>
        <span className={`ic ${isPack ? "text-pop" : ""}`} aria-hidden><Icon kind={m.kind} /></span>
        <span className="nm">{m.title}</span>
        <span className="r marks">
          {isPack && <span className="mono">{pct}%</span>}
          {m.is_new && <span className="odot new" aria-label="new" />}
          <span className={`odot ${m.origin}`} aria-label={ORIGIN[m.origin]} />
          {m.synced && <Sync />}
        </span>
      </button>
    );
  };

  return (
    <>
      <div className="sbhead">
        <button className="brand sm" onClick={() => void app.backToLibrary()} aria-label="Back to library"><span className="back" aria-hidden>‹</span><span>Mindster</span></button>
        <div className="titlerow">
          <h3 title={course.title}>{course.title}</h3>
          <button className="ibtn" onClick={() => app.openTab("review")} aria-label="Add material" title="Add material">+</button>
          <button className="ibtn" onClick={() => app.openTab("review")} aria-label="Upload a PDF" title="Upload a PDF">↑</button>
        </div>
        {hasLms && (
          <div className="synccard">
            <Sync />
            <div className="flex-1"><b>Synced {ago(checked, now)}</b><span className="mono">Demo LMS · hourly</span></div>
            <button className="btn ghost sm" onClick={checkNow} disabled={checking}>{checking ? "…" : "Check now"}</button>
          </div>
        )}
      </div>

      <nav className="tree min-h-0 flex-1">
        {tab("overview", "home", "Course home")}
        {tab("map", "map", "Prerequisite map")}
        {tab("trace", "trace", "Test my understanding")}

        {chapters.map(ch => {
          const cs = inChapter(ch);
          return (
            <section key={ch.id} className="chap">
              <h4><span>Ch {ch.number} {ch.title}</span>{ch.page_from != null && <span className="mono">p{ch.page_from}{ch.page_to && ch.page_to !== ch.page_from ? `–${ch.page_to}` : ""}</span>}</h4>
              {ch.materials.length === 0 && cs.length === 0
                ? <p className="waiting">Waiting for slides. Your LMS is checked every hour, or <button onClick={() => app.openTab("review")}>add something by hand</button>.</p>
                : <>
                  {ch.materials.map(m => material(m, cs))}
                  {cs.length > 0 && <div className="concepts">{cs.map(concept)}</div>}
                </>}
            </section>
          );
        })}

        {chapters.length === 0 && <>
          <h4>Concepts <span className="mono">{concepts.length}</span></h4>
          {concepts.map(concept)}
        </>}
        {chapters.length > 0 && loose.length > 0 && <>
          <h4>Other concepts</h4>
          {loose.map(concept)}
        </>}

        <h4>Sources</h4>
        {(outline?.unfiled ?? []).map(m => material(m))}
        {chapters.length > 0 && course.files.map(f => (
          <button key={f.id} className="ti" onClick={() => app.openPage(1)}>
            <span className="ic" aria-hidden><Icon kind="doc" /></span><span className="nm">{f.filename}</span><span className="r mono">{f.page_count}p</span>
          </button>
        ))}
        {tab("review", "doc", pendingReview ? "Formula review" : "Uploads & review", pendingReview ? <span className="count">!</span> : undefined)}

        <h4>Gap notes</h4>
        {tab("gaps", "gap", "Saved gaps", open.size > 0 ? <span className="count">{open.size}</span> : undefined)}
        <p className="waiting">Missed quiz questions are saved here and read by your AI.</p>
      </nav>

      <div className="sbfoot">
        <ProfileMenu up />
        <div className="min-w-0"><b>{app.user?.display_name}</b><div className="mono legendrow">
          <span><i className="odot lms" />LMS</span><span><i className="odot mine" />Mine</span><span><i className="odot other" />Other</span><span><i className="odot new" />New</span>
        </div></div>
      </div>
    </>
  );
}
