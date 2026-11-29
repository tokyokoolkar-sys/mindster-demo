"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/store";
import type { Passage } from "@/lib/types";
import { errorText } from "./errorText";
import { FormulaRow } from "./FormulaRow";
import { SectionHead } from "./SectionHead";

// The result is tagged with the version it was loaded for, so a list from an older version never shows.
type Loaded = { vid: string; passages: Passage[] } | { vid: string; error: string };

export function FormulaReview() {
  const app = useApp();
  const course = app.course!;
  // A version with flagged formulas waits as "needs_formula_review" and is NOT active until they are fixed,
  // so check that version first; otherwise the active one.
  const pending = [...course.versions].reverse().find(v => v.status === "needs_formula_review");
  const versionId = pending?.id ?? course.active_source_version_id;
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    if (!versionId) return;
    let live = true;
    api.passages(course.id, versionId, true)
      .then(passages => { if (live) setLoaded({ vid: versionId, passages }); })
      .catch(err => { if (live) setLoaded({ vid: versionId, error: errorText(err) }); });
    return () => { live = false; };
  }, [course.id, versionId]);

  const current = loaded && versionId && loaded.vid === versionId ? loaded : null;

  let body;
  if (!versionId) body = <p className="text-soft">Upload a PDF first.</p>;
  else if (!current) body = <p className="text-soft">Loading…</p>;
  else if ("error" in current) body = <p role="alert" className="text-sm text-pop">{current.error}</p>;
  else if (current.passages.length === 0) body = <p className="text-ok">No formulas need checking.</p>;
  else body = current.passages.map(p => <FormulaRow key={p.id} passage={p} versionId={versionId} />);

  return (
    <section>
      <SectionHead title="Formulas to check">Formulas the parser was unsure of. Fix the LaTeX; the preview updates as you type.</SectionHead>
      {body}
    </section>
  );
}
