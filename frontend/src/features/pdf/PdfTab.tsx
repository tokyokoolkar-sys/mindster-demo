"use client";
// OWNER: part 1 (PDF viewer). react-pdf touches the DOM at import time, so it loads client-only.
import dynamic from "next/dynamic";

const PdfViewer = dynamic(() => import("./PdfViewer"), { ssr: false, loading: () => <p className="p-8 text-soft">Loading notes…</p> });

export function PdfTab() {
  return <PdfViewer />;
}
