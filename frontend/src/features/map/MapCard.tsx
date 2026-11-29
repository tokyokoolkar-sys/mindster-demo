"use client";
// Node card (opened by a node) and the colour legend. Both are overlays on the map: they carry data-overlay so the
// map's wheel and pan handling leaves them alone.
import type { Concept, Problem } from "@/lib/types";

export function NodeCard({ concept, needs, problem, loading, problemError, onNeed, onRead, onTest }: {
  concept: Concept;
  needs: Concept[];
  problem: Problem | null;
  loading: boolean;
  problemError: string | null;
  onNeed(id: string): void;
  onRead(page: number): void;
  onTest(problemId: string): void;
}) {
  const page = concept.page;
  const testLabel = problem ? "Test me on this" : loading ? "Loading questions…" : problemError ? "Test me on this" : "No question for this concept yet";

  return (
    <section data-overlay aria-label={concept.name} className="glass absolute bottom-4 left-4 w-[calc(100%-2rem)] max-w-sm rounded-2xl p-5">
      <h2 className="font-serif text-2xl">{concept.name}</h2>
      <p className="mt-1 text-sm text-soft">{concept.summary}</p>

      {page !== null && <button className="btn ghost mt-4 !py-1.5" onClick={() => onRead(page)}>Read on page {page}</button>}

      <div className="label mt-4 mb-1.5">Needs:</div>
      {needs.length === 0
        ? <p className="text-sm text-soft">Nothing before this one.</p>
        : <div className="flex flex-wrap gap-1.5">
            {needs.map(c => (
              <button key={c.id} onClick={() => onNeed(c.id)} className="rounded-full px-2.5 py-1 text-xs shadow-[inset_0_0_0_1px_var(--line)] hover:text-pop">{c.name}</button>
            ))}
          </div>}

      <div className="mt-4">
        <button className="btn" disabled={!problem} onClick={() => problem && onTest(problem.id)}>{testLabel}</button>
      </div>
      {problemError && <p role="alert" className="mt-2 text-sm text-pop">{problemError}</p>}
    </section>
  );
}

export function Legend() {
  return (
    <ul data-overlay aria-label="Legend" className="glass absolute right-4 bottom-4 flex flex-col gap-2 rounded-xl px-3 py-2.5">
      <li className="flex items-center gap-2">
        <svg width="28" height="16" aria-hidden><circle cx="14" cy="8" r="6" style={{ fill: "var(--ink)", stroke: "var(--pop)" }} strokeWidth="3" /></svg>
        <span className="label">possible gap</span>
      </li>
      <li className="flex items-center gap-2">
        <svg width="28" height="16" aria-hidden><circle cx="14" cy="8" r="6" style={{ fill: "var(--ink)", stroke: "var(--ok)" }} strokeWidth="3" /></svg>
        <span className="label">fixed</span>
      </li>
      <li className="flex items-center gap-2">
        <svg width="28" height="16" aria-hidden><line x1="2" x2="26" y1="8" y2="8" strokeWidth="1.5" strokeDasharray="3 5" style={{ stroke: "color-mix(in srgb, var(--ink) 28%, transparent)" }} /></svg>
        <span className="label">unreviewed link</span>
      </li>
    </ul>
  );
}
