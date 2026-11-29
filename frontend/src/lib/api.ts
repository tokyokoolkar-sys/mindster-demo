// Typed client for the FastAPI backend. Always relative /api/... paths: next.config.ts rewrites them to
// the backend, so the session cookie stays same-origin. Every error is thrown as ApiError with the
// backend's human-readable `detail` (safe to show to the student as-is).
import type {
  AskResponse, Course, CourseDetail, Edge, Gap, GapAction, Graph, Outline, Passage, Problem, Trace, TraceStartResponse, User,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.body = JSON.stringify(body); (init.headers as Record<string, string>)["content-type"] = "application/json"; }
  const res = await fetch(path, init);
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    // FastAPI validation errors (422) come as a list of {msg}; everything else as a string.
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: { msg?: string }) => x.msg).join("; ") : `Request failed (${res.status}).`;
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

const c = (cid: string) => `/api/courses/${cid}`;

export const api = {
  // auth
  me: () => call<User>("GET", "/api/auth/me"),
  login: (email: string, password: string) => call<User>("POST", "/api/auth/login", { email, password }),
  register: (email: string, password: string, display_name: string) => call<User>("POST", "/api/auth/register", { email, password, display_name }),
  demo: (which: "a" | "b") => call<User>("POST", `/api/auth/demo/${which}`),
  logout: () => call<void>("POST", "/api/auth/logout"),

  // courses
  courses: () => call<Course[]>("GET", "/api/courses"),
  course: (cid: string) => call<CourseDetail>("GET", c(cid)),
  createCourse: (title: string, code: string) => call<Course>("POST", "/api/courses", { title, code }),
  graph: (cid: string) => call<Graph>("GET", `${c(cid)}/graph`),
  outline: (cid: string) => call<Outline>("GET", `${c(cid)}/outline`),
  /** Up to 3 PDFs, 20 MB each. Field name must be `files`. 422 detail explains rejections. */
  upload: (cid: string, files: File[]) => {
    const fd = new FormData(); files.forEach(f => fd.append("files", f));
    return call<{ version_id: string; status: string; total_pages: number; passage_count: number; flagged_passage_ids: string[] }>("POST", `${c(cid)}/versions/upload`, fd);
  },
  /** URL of the original PDF, for react-pdf. */
  fileUrl: (cid: string, vid: string, fid: string) => `${c(cid)}/versions/${vid}/files/${fid}`,
  /** URL of one rendered page (1-based), as PNG. */
  pageUrl: (cid: string, vid: string, fid: string, page: number) => `${c(cid)}/versions/${vid}/pages/${page}.png?file_id=${fid}`,
  passages: (cid: string, vid: string, flagged: boolean) => call<Passage[]>("GET", `${c(cid)}/versions/${vid}/passages?flagged=${flagged}`),
  /** 409 if the version was replaced by a newer upload. */
  editPassage: (cid: string, vid: string, pid: string, normalized_latex_text: string) =>
    call<Passage & { version_status: string }>("PATCH", `${c(cid)}/versions/${vid}/passages/${pid}`, { normalized_latex_text }),
  reviewEdge: (cid: string, vid: string, eid: string, review_status: "approved" | "rejected", reviewer_note?: string) =>
    call<Edge>("PATCH", `${c(cid)}/versions/${vid}/edges/${eid}`, { review_status, reviewer_note: reviewer_note ?? null }),

  // study
  problems: (cid: string, practice = false) => call<Problem[]>("GET", `${c(cid)}/problems?practice=${practice}`),
  /** Throws ApiError 429 (budget used up) or 503 (AI unavailable): show err.message. */
  ask: (cid: string, question: string) => call<AskResponse>("POST", `${c(cid)}/study/ask`, { question }),

  // trace
  traceStart: (cid: string, problem_id: string, root_answer: string) => call<TraceStartResponse>("POST", `${c(cid)}/trace/start`, { problem_id, root_answer }),
  /** Returns the Trace directly (not wrapped). Pass a fresh key per answer; reuse the same key only to retry the same answer. */
  traceStep: (cid: string, tid: string, answer: string, idempotency_key: string) => call<Trace>("POST", `${c(cid)}/trace/${tid}/step`, { answer, idempotency_key }),

  // gaps
  saveGap: (cid: string, trace_id: string) => call<Gap>("POST", `/api/courses/${cid}/gaps`, { trace_id }),
  gaps: (cid: string) => call<Gap[]>("GET", `/api/courses/${cid}/gaps`),
  reviewQueue: (cid: string) => call<Gap[]>("GET", `/api/courses/${cid}/review-queue`),
  /** 409 when practising a rejected gap: show err.message. */
  gapAction: (gid: string, action: GapAction) => call<Gap>("PATCH", `/api/gaps/${gid}`, { action }),
};

/** A key for /trace/step: 8-64 chars of [A-Za-z0-9_-]. */
export const stepKey = () => "k" + crypto.randomUUID().replaceAll("-", "");
