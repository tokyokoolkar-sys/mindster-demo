"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { MathText } from "@/lib/math";
import { useApp } from "@/lib/store";
import type { Passage } from "@/lib/types";
import { errorText } from "./errorText";

export function FormulaRow({ passage, versionId }: { passage: Passage; versionId: string }) {
  const app = useApp();
  const course = app.course!;
  const [draft, setDraft] = useState(passage.normalized_latex_text);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (saved) return <p className="border-t border-line py-4 text-ok">Saved</p>;

  const canSave = draft.trim() !== "" && draft !== passage.normalized_latex_text && !busy;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const res = await api.editPassage(course.id, versionId, passage.id, draft);
      setSaved(true);
      // The last fix activates the version: reload so the PDF, map and chat use it.
      if (res.version_status !== "needs_formula_review") await app.reloadCourse();
    } catch (err) {
      // 409 arrives here too: the version was replaced while the row was open.
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border-t border-line py-4">
      <div className="flex items-center justify-between">
        <span className="label">Page {passage.page_number}</span>
        <button type="button" className="btn ghost" onClick={() => app.openPage(passage.page_number)}>View page</button>
      </div>
      <div className="mt-2"><MathText text={draft} /></div>
      <textarea
        className="inp mt-2 font-mono text-sm"
        rows={4}
        aria-label={`Formula text, page ${passage.page_number}`}
        value={draft}
        onChange={e => setDraft(e.target.value)}
      />
      <div className="mt-2 flex items-center gap-3">
        <button type="button" className="btn" disabled={!canSave} onClick={save}>Save</button>
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-pop">{error}</p>}
    </div>
  );
}
