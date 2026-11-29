// Types for the FastAPI backend, written from real responses in contracts/samples.json and the route code.
// The backend returns plain dicts, so these are the source of truth for the frontend.

export type User = { id: string; email: string; display_name: string };

export type Course = { id: string; title: string; code: string; active_source_version_id: string | null };
export type SourceVersion = { id: string; version_number: number; status: string; total_pages: number; total_concepts: number };
export type SourceFile = { id: string; filename: string; page_count: number };
export type CourseDetail = Course & { versions: SourceVersion[]; files: SourceFile[] };

export type ReviewStatus = "approved" | "rejected" | "pending" | string;
export type Concept = { id: string; slug: string; name: string; summary: string; review_status: ReviewStatus; page: number | null };
export type Edge = {
  id: string; from_concept_id: string; to_concept_id: string; edge_type: "requires" | string;
  review_status: ReviewStatus; confidence: number; evidence_passage_id: string | null; evidence_page: number | null; reviewer_note: string | null;
};
// Direction, checked against `outline` in samples.json: from_concept_id is the PREREQUISITE, to_concept_id is the
// concept that needs it. "Exponent rules -> Power rule for derivatives" means Power rule requires Exponent rules.
export type Graph = { concepts: Concept[]; edges: Edge[]; outline: string };

// GET /versions/{vid}/passages?flagged=true|false
export type Passage = {
  id: string; page_number: number; chunk_index: number; normalized_latex_text: string;
  formula_review_status: "flagged" | "ok" | "corrected" | string; source_file_id: string;
};

export type Problem = { id: string; prompt_text: string; target_concept_id: string; is_practice: boolean };

// POST /study/ask
// "supported": answer with claims. "insufficient_evidence": answer_markdown is a fixed refusal, claims may be [].
// "conflicting_sources": conflict_note explains which pages disagree (page numbers, not ids).
// Errors are HTTP, not statuses: 429 = AI budget used up, 503 = AI unavailable, 409 = course has no ready sources.
export type AskStatus = "supported" | "insufficient_evidence" | "conflicting_sources";
export type Claim = { statement: string; passage_id: string; quote: string; page_number: number };
export type Evidence = { label: string; passage_id: string; page_number: number };
export type AskMeta = { cache_hit: boolean; replay: boolean; latency_ms: number; cost_idr: number; model_id?: string };
export type AskResponse = {
  status: AskStatus; answer_markdown: string; claims: Claim[]; dropped_count: number;
  conflict_note: string | null; page_jump: number | null; evidence: Evidence[]; meta: AskMeta;
};

// Trace. NOTE the two shapes: /trace/start wraps the trace in {outcome, trace}; /trace/{id}/step returns the Trace itself.
export type TraceCheck = { concept_name: string; prompt_text: string; is_clarification: boolean };
export type TraceHistoryItem = { concept_name: string; answer: string; grade: "pass" | "fail" | string };
export type TraceGap = { concept_id: string; concept_name: string; evidence: { passage_id: string; page_number: number; text: string } };
// active: show current_check. stopped_gap_found: outcome "candidate_gap", show gap + note, offer "Save gap".
// stopped_limit_reached / stopped_slip_or_unclear: outcome careless_slip | unclear | insufficient_evidence, show note.
export type TraceStatus = "active" | "stopped_gap_found" | "stopped_limit_reached" | "stopped_slip_or_unclear";
export type Trace = {
  trace_id: string; status: TraceStatus; outcome: string | null; step_index: number; total_steps: number; attempt_no: number;
  current_check: TraceCheck | null; history: TraceHistoryItem[]; gap: TraceGap | null; note: string | null; practice_problem: Problem | null;
};
// outcome "correct": the root answer was right, trace null, nothing to trace.
// outcome "clarify": could not read the answer, show `message`, trace null.
// outcome "trace": trace is set (a new one, or the already active one for this problem).
export type TraceStartResponse =
  | { outcome: "correct"; trace: null }
  | { outcome: "clarify"; message: string; trace: null }
  | { outcome: "trace"; trace: Trace };

// Gaps (POST /courses/{cid}/gaps, GET /gaps, GET /review-queue, PATCH /gaps/{id})
export type GapStatus = "tentative" | "confirmed_by_student" | "rejected_by_student" | "remediated" | string;
export type Gap = {
  id: string; concept_id: string; concept_name: string; status: GapStatus; uncertainty_summary: string;
  next_review_at: string; remediation_pass_count: number; evidence_page: number;
};
export type GapAction = "confirm" | "reject" | "practice_pass" | "practice_fail";

// GET /courses/{id}/outline
export type Material = {
  id: string; chapter_id: string | null; title: string; kind: "slides" | "doc" | "assignment" | "pack";
  origin: "lms" | "mine" | "other"; synced: boolean; is_new: boolean; source_file_id: string | null; page_from: number | null; is_demo: boolean;
};
export type Chapter = { id: string; number: number; title: string; page_from: number | null; page_to: number | null; materials: Material[] };
export type Outline = { chapters: Chapter[]; unfiled: Material[] };
