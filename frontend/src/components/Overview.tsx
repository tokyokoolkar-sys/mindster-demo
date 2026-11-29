"use client";
// Course home, as in the mockup: sources table, concept chips, practice problems, what is planned.
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ProblemText } from "@/lib/math";
import { useApp } from "@/lib/store";
import type { Problem } from "@/lib/types";

const MAX_FILES = 3;

export function Overview() {
  const app = useApp();
  const course = app.course!;
  const version = course.versions.find(v => v.id === course.active_source_version_id);
  const pending = [...course.versions].reverse().find(v => v.status === "needs_formula_review");
  const [problems, setProblems] = useState<Problem[]>([]);
  const [flagged, setFlagged] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    Promise.all([api.problems(course.id), api.problems(course.id, true)])
      .then(([a, b]) => { if (live) setProblems([...a, ...b]); }).catch(() => {});
    return () => { live = false; };
  }, [course.id]);
  const reviewVid = pending?.id ?? version?.id;
  useEffect(() => {
    let live = true;
    if (reviewVid) api.passages(course.id, reviewVid, true).then(p => { if (live) setFlagged(p.filter(x => x.formula_review_status === "flagged").length); }).catch(() => {});
    return () => { live = false; };
  }, [course.id, reviewVid]);

  const conceptName = new Map((app.graph?.concepts ?? []).map(c => [c.id, c.name]));
  const gapIds = new Set(app.gaps.filter(g => g.status !== "rejected_by_student" && g.status !== "remediated").map(g => g.concept_id));
  const concepts = app.graph?.concepts ?? [];
  const room = MAX_FILES - course.files.length;

  return (
    <div className="doc">
      <div className="crumb">Library / {course.title}</div>
      <h1>{course.title}</h1>
      <div className="mono">
        {course.code} · {course.files.length === 0 ? "no sources yet"
          : `${course.files.length} source${course.files.length === 1 ? "" : "s"} · ${version?.total_pages ?? 0} pages · ${version?.total_concepts ?? concepts.length} concepts`}
      </div>

      <h2>Sources</h2>
      {course.files.length === 0 ? (
        <div className="glass pcard row">
          <div className="flex-1"><b className="!mt-0">Upload up to 3 PDFs</b><p>20 MB each. Scanned PDFs are refused, since there is no text to cite.</p></div>
          <button className="btn" onClick={() => app.openTab("review")}>Choose PDF</button>
        </div>
      ) : (
        <>
          <table className="tbl">
            <thead><tr><th>File</th><th>Pages</th><th>Formulas</th><th>Status</th></tr></thead>
            <tbody>
              {course.files.map(f => (
                <tr key={f.id} className="click" onClick={() => app.openPage(1)}>
                  <td>▤ {f.filename}</td>
                  <td>{f.page_count}</td>
                  <td>{flagged === null ? <span className="mono">…</span> : flagged > 0
                    ? <button className="tag replay" onClick={e => { e.stopPropagation(); app.openTab("review"); }}>{flagged} to review</button>
                    : <span className="tag working">0 flagged</span>}</td>
                  <td>{pending ? <span className="tag replay">Needs review</span> : version ? <span className="tag working">Ready</span> : <span className="tag planned">Processing</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row mt-3">
            <button className="btn ghost sm" onClick={() => app.openTab("review")} disabled={room <= 0}>+ Add a PDF</button>
            <span className="mono">{room > 0 ? `${room} more allowed` : "3 of 3 used"}</span>
          </div>
        </>
      )}

      {concepts.length > 0 && <>
        <h2>Concepts in this course</h2>
        <div className="chips">
          {concepts.map(c => <button key={c.id} className={`chip ${gapIds.has(c.id) ? "gap" : ""}`} onClick={() => app.highlightConcept(c.id)}>{c.name}</button>)}
        </div>
      </>}

      {problems.length > 0 && <>
        <h2>Practice problems <span className="tag working">Working</span></h2>
        <table className="tbl">
          <tbody>
            {problems.map(p => (
              <tr key={p.id} className={p.is_practice ? undefined : "click"} onClick={p.is_practice ? undefined : () => app.startTrace(p.id)}>
                <td><ProblemText text={p.prompt_text} /></td>
                <td className="mono">{conceptName.get(p.target_concept_id) ?? ""}{p.is_practice && " · practice"}</td>
                <td className="text-right">
                  {p.is_practice ? <span className="mono">after a gap</span>
                    : <button className="btn sm" onClick={e => { e.stopPropagation(); app.startTrace(p.id); }}>Try it</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </>}

      <h2>Coming later</h2>
      <div className="cards3">
        <div className="glass pcard"><span className="tag planned">Planned</span><b>✦ Study pack per chapter</b><p>A summary, flashcards and a quiz built from the chapter&apos;s pages. A wrong quiz answer would save a gap, like the trace does.</p></div>
        <div className="glass pcard"><span className="tag planned">Planned</span><b>⇄ LMS sync</b><p>New slides would arrive from your campus LMS every hour, instead of you uploading them.</p></div>
        <div className="glass pcard"><span className="tag planned">Planned</span><b>✳ Your own concept map</b><p>Today traces use the reviewed Calculus I map. Later, maps proposed from your own PDFs, after you approve the links.</p></div>
      </div>
    </div>
  );
}
