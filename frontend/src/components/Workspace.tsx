"use client";
// Three panes: course outline (left, see Sidebar), open tabs over the centre, Ask (right). The centre tabs
// and the chat are owned by feature folders under src/features; this file only lays them out.
// data-cam sets each pane's depth for the camera move.
import { useState } from "react";
import { useApp, type Tab } from "@/lib/store";
import { Overview } from "./Overview";
import { Sidebar } from "./Sidebar";
import { PlannedLms, PlannedPack } from "./Planned";
import { PdfTab } from "@/features/pdf/PdfTab";
import { MapTab } from "@/features/map/MapTab";
import { ChatPane } from "@/features/study/ChatPane";
import { TraceTab } from "@/features/study/TraceTab";
import { GapsTab } from "@/features/study/GapsTab";
import { ReviewTab } from "@/features/review/ReviewTab";

const PANELS: Record<Tab, () => React.ReactNode> = {
  overview: Overview, pdf: PdfTab, map: MapTab, trace: TraceTab, gaps: GapsTab, review: ReviewTab, "planned-pack": PlannedPack, "planned-lms": PlannedLms,
};

export function Workspace() {
  const app = useApp();
  const course = app.course!;
  // Open tabs, in the order they were opened. A tab stays mounted (hidden) while open, so a trace in progress,
  // the PDF scroll position and the map view survive switching, e.g. "Read page" from a trace result and back.
  const [open, setOpen] = useState<Tab[]>(() => [app.tab]);
  if (!open.includes(app.tab)) setOpen([...open, app.tab]);
  const close = (t: Tab) => {
    const rest = open.filter(x => x !== t);
    setOpen(rest);
    if (app.tab === t) app.openTab(rest[Math.max(0, open.indexOf(t) - 1)] ?? "overview");
  };

  const pdfName = course.files[0]?.filename ?? "Notes";
  const name = (t: Tab) => ({ overview: "Course home", pdf: pdfName, map: "Prerequisite map", trace: "Test my understanding", gaps: "Saved gaps",
    review: "Sources & review", "planned-pack": "Study packs", "planned-lms": "LMS sync" })[t];
  return (
    <div className="nb">
      <aside data-cam="1.3" className="pane glass flex min-h-0 flex-col overflow-hidden" aria-label="Course contents">
        <Sidebar />
      </aside>

      <section data-cam="1" className="pane glass" aria-label="Workspace">
        <div className="tabs" aria-label="Open tabs">
          {open.map(t => (
            <div key={t} className={`tab ${app.tab === t ? "on" : ""}`}>
              <button className="bg-transparent" aria-current={app.tab === t ? "page" : undefined} onClick={() => app.openTab(t)}>{name(t)}</button>
              {open.length > 1 && <button className="x" onClick={() => close(t)} aria-label={`Close ${name(t)}`}>×</button>}
            </div>
          ))}
        </div>
        <div className="center">
          {open.map(t => {
            const Panel = PANELS[t];
            return (
              <div key={t} hidden={app.tab !== t} className={`absolute inset-0 overflow-auto ${app.tab === t ? "viewin" : ""}`}>
                <Panel />
              </div>
            );
          })}
        </div>
      </section>

      <aside data-cam=".85" className="pane glass" aria-label="Ask">
        <ChatPane />
      </aside>
    </div>
  );
}
