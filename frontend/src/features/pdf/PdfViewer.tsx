"use client";
// OWNER: part 1. Working react-pdf 11 pattern: worker set in THIS module (react-pdf requires the same
// module that renders <Document>), text layer CSS imported, file served by the backend through /api.
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/store";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

const SCALES = [0.8, 1, 1.2, 1.4, 1.6];
const SHEET_MAX = 820;
const SIDE_GAP = 64;
const FLASH_MS = 1600;

/** Lowercase, collapse all whitespace to one space, trim. Applied to both the quote and each text item. */
const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();

/** customTextRenderer returns HTML, so every text item is escaped before it is returned. */
function escapeHtml(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// Jumps are instant: a smooth scroll is cancelled while the tab's entrance animation runs, and
// gliding past many pages helps no one. The flash ring shows where the jump landed.
function scrollToPage(page: number) {
  const el = document.getElementById(`pdf-page-${page}`);
  if (!el) return;
  el.scrollIntoView({ behavior: "auto", block: "start" });
}

// Last PDF request handled. Module-level so that switching tabs away and back does not jump again,
// while a request made while this tab was not mounted (openPage switches the tab and the nonce together) still scrolls.
let handledNonce = 0;

export default function PdfViewer() {
  const app = useApp();
  const course = app.course!;
  const containerRef = useRef<HTMLDivElement>(null);
  const pending = useRef<{ page: number; flash: boolean } | null>(null);
  const flashTimer = useRef<number | undefined>(undefined);
  // Page the last jump landed on. Its first render re-anchors the scroll, because pages above it are still sizing.
  const settling = useRef<number | null>(null);

  const [fileId, setFileId] = useState<string | null>(null);
  const [containerWidth, setContainerWidth] = useState(0);
  const [scaleIdx, setScaleIdx] = useState(1);
  const [current, setCurrent] = useState(1);
  const [loaded, setLoaded] = useState<{ fileId: string; numPages: number } | null>(null);
  const [failed, setFailed] = useState<{ fileId: string; message: string } | null>(null);
  const [flashPage, setFlashPage] = useState<number | null>(null);

  const vid = course.active_source_version_id;
  const file = course.files.find(f => f.id === fileId) ?? course.files[0] ?? null;
  const scale = SCALES[scaleIdx];
  const numPages = file && loaded?.fileId === file.id ? loaded.numPages : 0;
  const pageWidth = Math.max(0, Math.min(containerWidth - SIDE_GAP, SHEET_MAX)) * scale;
  const pagesReady = numPages > 0 && pageWidth > 0;
  const quote = app.pdf.quote ? norm(app.pdf.quote) : "";
  const hitPage = numPages ? Math.min(Math.max(app.pdf.page, 1), numPages) : 0;

  // Only the requested page gets this renderer, and only while the request carries a quote.
  const renderHit = useMemo(() => ({ str }: { str: string }) => {
    const s = norm(str);
    const hit = s.length >= 3 && (quote.includes(s) || s.includes(quote));
    return hit ? `<mark class="pdf-hit">${escapeHtml(str)}</mark>` : escapeHtml(str);
  }, [quote]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    // A hidden tab measures 0; keep the last real width so its pages are not torn down.
    const ro = new ResizeObserver(([entry]) => { if (entry.contentRect.width > 0) setContainerWidth(entry.contentRect.width); });
    ro.observe(el);
    // Measure once now as well: ResizeObserver callbacks wait for a rendered frame, which a background tab may not get.
    const id = requestAnimationFrame(() => setContainerWidth(el.clientWidth));
    setTimeout(() => setContainerWidth(w => w || el.clientWidth), 0);
    return () => { ro.disconnect(); cancelAnimationFrame(id); };
  }, []);

  // Current page is the most visible one.
  useEffect(() => {
    const root = containerRef.current;
    if (!root || !pagesReady) return;
    const ratios = new Map<number, number>();
    const io = new IntersectionObserver(entries => {
      for (const e of entries) ratios.set(Number((e.target as HTMLElement).dataset.page), e.intersectionRatio);
      let best = 0, bestRatio = -1;
      for (const [page, r] of ratios) if (r > bestRatio || (r === bestRatio && page < best)) { best = page; bestRatio = r; }
      if (best) setCurrent(best);
    }, { threshold: [0, 0.25, 0.5, 0.75, 1] });
    root.querySelectorAll<HTMLElement>("[data-page]").forEach(el => io.observe(el));
    return () => io.disconnect();
  }, [pagesReady]);

  // A new request (nonce) or a file switch queues a jump; it runs once the pages exist.
  useEffect(() => {
    if (app.pdf.nonce !== 0 && app.pdf.nonce !== handledNonce) {
      handledNonce = app.pdf.nonce;
      pending.current = { page: app.pdf.page, flash: true };
    }
    if (!pending.current || !pagesReady) return;
    const { page, flash } = pending.current;
    pending.current = null;
    const target = Math.min(Math.max(page, 1), numPages);
    setCurrent(target);
    settling.current = target;
    scrollToPage(target);
    if (flash) {
      window.clearTimeout(flashTimer.current);
      setFlashPage(target);
      flashTimer.current = window.setTimeout(() => setFlashPage(null), FLASH_MS);
    }
  }, [app.pdf.nonce, app.pdf.page, pagesReady, numPages]);

  useEffect(() => () => window.clearTimeout(flashTimer.current), []);

  function chooseFile(id: string) {
    setFileId(id);
    setFailed(null);
    setCurrent(1);
    pending.current = { page: 1, flash: false };
  }

  function goTo(page: number) {
    const target = Math.min(Math.max(page, 1), numPages);
    setCurrent(target);
    scrollToPage(target);
  }

  const fileUrl = vid && file ? api.fileUrl(course.id, vid, file.id) : null;

  return (
    <div ref={containerRef} className={`pdf-viewer min-h-full`}>
      {!file || !fileUrl ? (
        <p className="p-8 text-soft">No PDF in this course yet.</p>
      ) : (
        <>
          {/* Sticky lives on this outer wrapper: .glass sets position:relative, which would override the sticky utility. */}
          <div className="sticky top-0 z-10">
            <div className="glass flex flex-wrap items-center gap-3 px-4 py-2">
              {course.files.length > 1 && (
                <select className="inp" aria-label="PDF file" value={file.id} onChange={e => chooseFile(e.target.value)}>
                  {course.files.map(f => <option key={f.id} value={f.id}>{f.filename}</option>)}
                </select>
              )}
              <span className="label">Page {current} / {numPages || "—"}</span>
              <button className="btn ghost" onClick={() => goTo(current - 1)} disabled={current <= 1}>Previous</button>
              <button className="btn ghost" onClick={() => goTo(current + 1)} disabled={current >= numPages}>Next</button>
              <span className="ml-auto flex items-center gap-2">
                <button className="btn ghost" aria-label="Zoom out" onClick={() => setScaleIdx(i => Math.max(0, i - 1))} disabled={scaleIdx === 0}>−</button>
                <span className="label w-12 text-center">{Math.round(scale * 100)}%</span>
                <button className="btn ghost" aria-label="Zoom in" onClick={() => setScaleIdx(i => Math.min(SCALES.length - 1, i + 1))} disabled={scaleIdx === SCALES.length - 1}>+</button>
              </span>
            </div>
          </div>

          {failed?.fileId === file.id ? (
            <div role="alert" className="p-8">
              <p>Could not load this PDF.</p>
              <p className="text-soft">{failed.message}</p>
            </div>
          ) : (
            <Document
              key={file.id}
              file={fileUrl}
              className="flex flex-col gap-6 px-8 pb-8 pt-4"
              suspense={false}
              loading={<p className="p-8 text-soft">Loading notes…</p>}
              error={null}
              onLoadSuccess={doc => setLoaded({ fileId: file.id, numPages: doc.numPages })}
              onLoadError={err => setFailed({ fileId: file.id, message: err.message })}
            >
              {pagesReady && Array.from({ length: numPages }, (_, i) => i + 1).map(n => (
                <div key={n} id={`pdf-page-${n}`} data-page={n} className="mx-auto w-fit scroll-mt-16">
                  <p className="label mb-2">p. {n}</p>
                  <div className={`bg-sheet shadow-lg rounded ${flashPage === n ? "pdf-flash" : ""}`} style={{ minHeight: Math.round(pageWidth * 1.414) }}>
                    <Page
                      pageNumber={n}
                      width={pageWidth}
                      renderAnnotationLayer={false}
                      renderTextLayer
                      customTextRenderer={quote && n === hitPage ? renderHit : undefined}
                      onRenderSuccess={() => {
                        if (settling.current !== n) return;
                        settling.current = null;
                        scrollToPage(n);
                      }}
                    />
                  </div>
                </div>
              ))}
            </Document>
          )}
        </>
      )}
    </div>
  );
}
