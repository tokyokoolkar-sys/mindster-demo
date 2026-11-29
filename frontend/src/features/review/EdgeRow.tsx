"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/store";
import type { Edge } from "@/lib/types";
import { errorText } from "./errorText";

export function EdgeRow({ edge, versionId, fromName, toName }: {
  edge: Edge; versionId: string; fromName: string; toName: string;
}) {
  const app = useApp();
  const course = app.course!;
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function review(status: "approved" | "rejected") {
    setBusy(true);
    setError(null);
    try {
      await api.reviewEdge(course.id, versionId, edge.id, status, note || undefined);
      await app.reloadCourse();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="border-t border-line py-4">
      <p>
        <span className="font-serif text-lg">{toName}</span> needs <span className="font-serif text-lg">{fromName}</span>
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-3">
        <span className="label">confidence {Math.round(edge.confidence * 100)}%</span>
        {edge.evidence_page !== null && (
          <button type="button" className="text-sm hover:text-pop" onClick={() => app.openPage(edge.evidence_page!)}>
            Evidence, page {edge.evidence_page}
          </button>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input
          className="inp min-w-0 flex-1"
          placeholder="Note (optional)"
          aria-label="Note (optional)"
          maxLength={500}
          value={note}
          disabled={busy}
          onChange={e => setNote(e.target.value)}
        />
        <button type="button" className="btn" disabled={busy} onClick={() => review("approved")}>Approve</button>
        <button type="button" className="btn ghost" disabled={busy} onClick={() => review("rejected")}>Reject</button>
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-pop">{error}</p>}
    </li>
  );
}
