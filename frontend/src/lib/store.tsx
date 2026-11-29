"use client";
// App state and the cross-part interface. Every feature reads and acts through useApp(); no feature
// imports another feature. The methods below are the only way parts talk to each other:
//   openPage(page, quote?)      citation / gap evidence -> PDF tab, scrolled to that page, quote highlighted
//   highlightConcept(id, path?) trace / gaps -> map tab lights a concept (and optionally a path of concept ids)
//   openTab(tab)                switch the centre tab
//   startTrace(problemId?)      any part -> trace tab, starting the given problem (or the first non-practice one)
//   refreshGaps()               after saving or acting on a gap; Gaps tab and the left tree read `gaps`
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import { cameraMove, stage } from "./camera";
import type { CourseDetail, Course, Gap, Graph, User } from "./types";

export type View = "signin" | "library" | "workspace";
export type Tab = "overview" | "pdf" | "map" | "trace" | "gaps" | "review" | "planned-pack" | "planned-lms";
export type Theme = "paper" | "chalk" | "signal";

export type AppState = {
  view: View; user: User | null; theme: Theme;
  courses: Course[];
  course: CourseDetail | null; graph: Graph | null; gaps: Gap[];
  tab: Tab;
  /** Requested PDF position. `nonce` changes on every request, so asking for the same page again still scrolls. */
  pdf: { page: number; quote: string | null; nonce: number };
  /** Concept the map should light; `path` is an ordered list of concept ids to draw as a route. */
  highlight: { conceptId: string | null; path: string[] };
  /** Problem the trace tab should start; null = let the tab pick. `nonce` as above. */
  trace: { problemId: string | null; nonce: number };
};

export type AppActions = {
  setTheme(t: Theme): void;
  signIn(user: User): Promise<void>;
  /** Page load with a valid session: straight to the library, no camera move. */
  resume(user: User, courses: Course[]): void;
  signOut(): Promise<void>;
  openCourse(id: string): Promise<void>;
  backToLibrary(): Promise<void>;
  reloadCourse(): Promise<void>;
  openTab(t: Tab): void;
  openPage(page: number, quote?: string | null): void;
  highlightConcept(conceptId: string | null, path?: string[]): void;
  startTrace(problemId?: string | null): void;
  refreshGaps(): Promise<void>;
};

const Ctx = createContext<(AppState & AppActions) | null>(null);

export function useApp() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside <AppProvider>");
  return v;
}

const initial: AppState = {
  view: "signin", user: null, theme: "paper", courses: [], course: null, graph: null, gaps: [], tab: "overview",
  pdf: { page: 1, quote: null, nonce: 0 }, highlight: { conceptId: null, path: [] }, trace: { problemId: null, nonce: 0 },
};

export function AppProvider({ children }: { children: ReactNode }) {
  const [s, set] = useState<AppState>(initial);
  const patch = useCallback((p: Partial<AppState>) => set(x => ({ ...x, ...p })), []);

  const setTheme = useCallback((theme: Theme) => { document.documentElement.dataset.theme = theme; patch({ theme }); }, [patch]);

  const signIn = useCallback(async (user: User) => {
    const courses = await api.courses();
    await cameraMove(stage.el, [0, 1], () => patch({ user, courses, view: "library" }));
  }, [patch]);

  const resume = useCallback((user: User, courses: Course[]) => patch({ user, courses, view: "library" }), [patch]);

  const signOut = useCallback(async () => {
    await api.logout().catch(() => {});
    // Nonces only ever grow, so a viewer that already handled request N never mistakes a new request for it.
    await cameraMove(stage.el, [0, -1], () => set(x => ({ ...initial, theme: x.theme, pdf: { ...initial.pdf, nonce: x.pdf.nonce }, trace: { ...initial.trace, nonce: x.trace.nonce } })));
  }, []);

  const openCourse = useCallback(async (id: string) => {
    const [course, graph, gaps] = await Promise.all([api.course(id), api.graph(id), api.gaps(id)]);
    await cameraMove(stage.el, [1, 0], () => set(x => ({ ...x, course, graph, gaps, view: "workspace", tab: "overview", highlight: { conceptId: null, path: [] }, pdf: { page: 1, quote: null, nonce: x.pdf.nonce } })));
  }, []);

  const backToLibrary = useCallback(async () => {
    const courses = await api.courses();
    await cameraMove(stage.el, [-1, 0], () => patch({ courses, view: "library", course: null, graph: null, gaps: [] }));
  }, [patch]);

  const reloadCourse = useCallback(async () => {
    if (!s.course) return;
    const [course, graph, gaps] = await Promise.all([api.course(s.course.id), api.graph(s.course.id), api.gaps(s.course.id)]);
    patch({ course, graph, gaps });
  }, [s.course, patch]);

  const openTab = useCallback((tab: Tab) => patch({ tab }), [patch]);
  const openPage = useCallback((page: number, quote: string | null = null) =>
    set(x => ({ ...x, tab: "pdf", pdf: { page, quote, nonce: x.pdf.nonce + 1 } })), []);
  const highlightConcept = useCallback((conceptId: string | null, path: string[] = []) =>
    set(x => ({ ...x, tab: "map", highlight: { conceptId, path } })), []);
  const startTrace = useCallback((problemId: string | null = null) =>
    set(x => ({ ...x, tab: "trace", trace: { problemId, nonce: x.trace.nonce + 1 } })), []);
  const refreshGaps = useCallback(async () => {
    if (!s.course) return;
    patch({ gaps: await api.gaps(s.course.id) });
  }, [s.course, patch]);

  const value = useMemo(() => ({
    ...s, setTheme, signIn, resume, signOut, openCourse, backToLibrary, reloadCourse, openTab, openPage, highlightConcept, startTrace, refreshGaps,
  }), [s, setTheme, signIn, resume, signOut, openCourse, backToLibrary, reloadCourse, openTab, openPage, highlightConcept, startTrace, refreshGaps]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
