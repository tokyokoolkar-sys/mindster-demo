"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { MathText } from "@/lib/math";
import { useApp } from "@/lib/store";
import type { Gap, GapAction, GapStatus } from "@/lib/types";
import { errorText } from "./errors";

const GROUPS: { title: string; statuses: GapStatus[] }[] = [
  { title: "To review", statuses: ["tentative", "confirmed_by_student"] },
  { title: "Fixed", statuses: ["remediated"] },
  { title: "Not a gap", statuses: ["rejected_by_student"] },
];

const CHIP: Record<string, string> = {
  tentative: "Possible gap",
  confirmed_by_student: "Confirmed",
  remediated: "Fixed",
  rejected_by_student: "Not a gap",
};

// The backend sends UTC as "YYYY-MM-DD HH:MM:SS"; make it an ISO string so Date reads it as UTC.
const reviewDate = (s: string) => new Date(s.replace(" ", "T") + "Z").toLocaleDateString();

export function GapsTab() {
  const app = useApp();
  const course = app.course!;
  const { refreshGaps, gaps } = app;
  const [queue, setQueue] = useState<Gap[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const loadQueue = useCallback(
    () => api.reviewQueue(course.id).then(setQueue).catch(() => setQueue([])),
    [course.id],
  );

  useEffect(() => {
    refreshGaps().catch(() => {});
    void loadQueue();
  }, [refreshGaps, loadQueue]);

  function setRowError(id: string, message: string) {
    setErrors(x => ({ ...x, [id]: message }));
  }

  async function act(g: Gap, action: GapAction) {
    setBusyId(g.id); setRowError(g.id, "");
    try {
      await api.gapAction(g.id, action);
      await refreshGaps();
      await loadQueue();
    } catch (e) {
      setRowError(g.id, errorText(e));
    } finally {
      setBusyId(null);
    }
  }

  async function practise(g: Gap) {
    setBusyId(g.id); setRowError(g.id, "");
    try {
      const list = await api.problems(course.id, true);
      const problem = list.find(p => p.target_concept_id === g.concept_id);
      if (problem) app.startTrace(problem.id);
      else setRowError(g.id, "No practice problem for this concept yet.");
    } catch (e) {
      setRowError(g.id, errorText(e));
    } finally {
      setBusyId(null);
    }
  }

  if (gaps.length === 0) {
    return (
      <div className="p-8">
        <p className="text-soft">No saved gaps yet. Run a check from Test my understanding.</p>
        <button type="button" className="btn ghost mt-4" onClick={() => app.openTab("trace")}>Test my understanding</button>
      </div>
    );
  }

  return (
    <div className="p-8">
      {queue.length > 0 && (
        <div className="rounded-xl border border-pop bg-pop/10 p-3 text-sm">
          {queue.length} {queue.length === 1 ? "gap is" : "gaps are"} due for review.
        </div>
      )}
      {GROUPS.map(group => {
        const items = gaps.filter(g => group.statuses.includes(g.status));
        if (items.length === 0) return null;
        return (
          <section key={group.title} className="mt-6">
            <h2 className="label mb-1">{group.title} · {items.length}</h2>
            {items.map(g => (
              <GapRow
                key={g.id}
                gap={g}
                busy={busyId === g.id}
                error={errors[g.id]}
                onAct={action => void act(g, action)}
                onPractise={() => void practise(g)}
              />
            ))}
          </section>
        );
      })}
    </div>
  );
}

function GapRow({ gap: g, busy, error, onAct, onPractise }: {
  gap: Gap; busy: boolean; error?: string; onAct: (a: GapAction) => void; onPractise: () => void;
}) {
  const app = useApp();
  const open = g.status === "tentative" || g.status === "confirmed_by_student";
  const button = "btn ghost !py-1.5";

  return (
    <div className="border-t border-line py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-serif text-xl">{g.concept_name}</h3>
        <span className="rounded-full px-2.5 py-1 text-xs shadow-[inset_0_0_0_1px_var(--line)]">{CHIP[g.status] ?? g.status}</span>
      </div>
      <p className="mt-1 text-sm text-soft"><MathText text={g.uncertainty_summary} /></p>
      <p className="label mt-2">Next review {reviewDate(g.next_review_at)} · {g.remediation_pass_count}/3 practice passes</p>

      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" className={button} onClick={() => app.openPage(g.evidence_page)}>Read page {g.evidence_page}</button>
        <button type="button" className={button} onClick={() => app.highlightConcept(g.concept_id)}>Show on map</button>
        {g.status === "tentative" && (
          <>
            <button type="button" className={button} disabled={busy} onClick={() => onAct("confirm")}>Yes, I struggle with this</button>
            <button type="button" className={button} disabled={busy} onClick={() => onAct("reject")}>Not a gap</button>
          </>
        )}
        {open && (
          <>
            <button type="button" className={button} disabled={busy} onClick={onPractise}>Practise</button>
            <button type="button" className={button} disabled={busy} onClick={() => onAct("practice_pass")}>I got it right</button>
            <button type="button" className={button} disabled={busy} onClick={() => onAct("practice_fail")}>I got it wrong</button>
          </>
        )}
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-pop">{error}</p>}
    </div>
  );
}
