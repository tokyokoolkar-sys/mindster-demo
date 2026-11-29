# Mindster: Build Spec v2

Revised 29 Nov 2026. Supersedes the "big one" spec (v1). Sources: the proposal revised 28 Nov (cited below as "P§n"), the improvement plan ("IP#n"), and the survey export (9 responses).

## 0. What changed from v1, and why

| # | v1 said | v2 says | Reason |
|---|---|---|---|
| 1 | Build the whole platform | Build one **vertical slice** first (§1), then widen | IP#1: no running code as of 28 Nov; judges weigh a working slice over breadth |
| 2 | Course deletion "cascades cleanly" | Explicit delete routine plus triggers for FTS5/vec0, cache, telemetry and files | SQLite foreign keys do not reach virtual tables, unlinked tables or disk |
| 3 | A failed check always halts with a gap | A failed **prerequisite** halts with a gap; a failed **target** goes to slip-or-gap triage | v1 steps (3) and (4) contradicted each other |
| 4 | `UNIQUE(trace_session_id, step_number)` | `UNIQUE(trace_session_id, step_number, attempt_no)` plus a client `idempotency_key` | A clarification retry needs a second row; recovery still must not duplicate |
| 5 | SymPy timeout in a worker thread | SymPy in a `ProcessPoolExecutor`, the worker killed on timeout | Python threads cannot be cancelled; a slow `simplify` would hold the CPU |
| 6 | `text-embedding-004` | `gemini-embedding-001`, `output_dimensionality=768`, L2-normalised | `text-embedding-004` was shut down on 14 Jan 2026 (Gemini API changelog); 001 needs manual normalisation below 3072 dimensions |
| 7 | `gemini-2.5-flash` hard-coded | `MODEL_ID` in env; benchmark the available Flash-class models in week 1, then freeze | P§5 says exactly this |
| 8 | Vision transcription on corrupt pages | **Flag only** in the core build: show the page image, the student/reviewer patches the text | P§3: "Unreadable formulas are flagged for correction"; it saves a model path |
| 9 | Self-upload approve/reject UI for edges | Core: only the reviewed seed graph is used for traces. Proposed edges are visible but traces run only on `approved` edges | P§3 core = "reviewed prerequisite graph"; IP §6 "don't make the trace fully autonomous" |
| 10 | Diagnostic items appear from nowhere | Seed pack holds them; a course without items for a concept **cannot trace that concept** and says so | Missing design; no LLM-written answer keys (P§6) |
| 11 | No root→concept mapping | Root problems come from the seed problem bank, each tagged with a target concept | Missing design; free-text mapping is a later feature |
| 12 | Citation check `partial_ratio ≥ 82` on any quote | Quote ≥ 20 characters, plus the score; a weak claim is dropped, and the answer is downgraded only if no claim is left | Short quotes such as `"3"` passed trivially |
| 13 | JWT or session | HTTP-only session cookie, server-side session table | One mechanism |
| 14 | No comparison mode | `TRACE_MODE=off` feature flag: Study only, no checks | P§8 matched comparison (trace-on vs trace-off); IP#3 differentiation proof |
| 15 | Survey treated as support for tracing | Survey framing kept as in P§2 (5 slips vs 1 earlier topic) and the false-diagnosis tests are the headline | IP#2; the export confirms the counts |

## 1. Build order (the vertical slice comes first)

From IP#1. Nothing in a later step starts before the earlier step runs end to end on the real Calculus PDF.

1. Upload one Calculus PDF → it is stored, and its page count is shown.
2. Text is extracted per page; passages carry page numbers; flagged formulas are visible.
3. Ask a question → hybrid retrieval returns ≤5 passages.
4. Answer with citations that pass both stages of the guard; clicking one jumps the PDF to that page.
5. Submit the wrong root attempt `2(3x+1)` for `y=(3x+1)^2`.
6. Run the seeded prerequisite checks (≤3).
7. Show a candidate gap with its evidence passage; save or reject it.

Done means: a person who has never seen Mindster can do steps 1–7 against the live backend with no replay fixture, and `run_eval.py` reports real numbers for §8.

Each feature is labelled in the UI and in the video as **Working**, **Replay** or **Planned** (IP#12).

## 2. Scope

| Tier | In | Not in |
|---|---|---|
| Core (gate 10 Dec) | One course pack, ≤3 text PDFs, ≤60 pages, 20–30 concepts; reviewed seed graph; cited Study; ≤3 checks; saved gaps; two isolated accounts; `TRACE_MODE` flag | Vision transcription, editing the student graph, multi-course |
| Final Day (16 Dec) | Automatic review queue; recovering an interrupted trace without duplicate attempts; fixing one recorded usability defect (P§7) | — |
| Stretch (only after the 10 Dec gate passes) | Brief checker, premise-aware answering | Grading, writing submissions |
| Later | LMS/Drive sync, multi-course, shared packs, version comparison | — |

## 3. Stack and layout

Python 3.12, FastAPI, Uvicorn; SQLite (WAL) with FTS5 and `sqlite-vec`; PyMuPDF; SymPy; NetworkX; RapidFuzz; `tiktoken` (`cl100k_base`, used only for counting chunk sizes). The frontend is Next.js with TypeScript, Tailwind, KaTeX and `react-pdf`. Exact versions are pinned in the lockfiles when the repo is created, not here.

```text
mindster/
├── docker-compose.yml          # 1 backend + 1 frontend, named volume /data (DB + PDFs)
├── .env.example                # GEMINI_API_KEY=, SESSION_SECRET=, MODEL_ID=, EMBED_MODEL=gemini-embedding-001, BUDGET_CAP_IDR=150000, TRACE_MODE=on
├── backend/app/
│   ├── main.py  config.py
│   ├── db/{schema.sql, session.py, repository.py, delete_course.py}
│   ├── ingestion/{pdf_pipeline.py, chunker.py, graph_builder.py}
│   ├── retrieval/{hybrid_search.py, citation_guard.py}
│   ├── math_engine/{normalizer.py, equivalence.py}
│   ├── trace/{state_machine.py, gap_scheduler.py}
│   ├── llm/{gemini_client.py, prompts.py, budget.py}
│   └── api/{routes_auth.py, routes_courses.py, routes_study.py, routes_trace.py, routes_gaps.py}
├── backend/seeds/calculus_i_pack.py    # graph gold key, diagnostic items, problem bank
├── backend/eval/{run_eval.py, citations_30.json, diagnostics_20.json, equivalence_cases.json}
└── frontend/src/...                    # three-pane workspace (§7)
```

## 4. Data model

The v1 DDL is kept except for the changes below. Every row-owning table carries `user_id` and `course_id`; every query in `repository.py` takes `(user_id, course_id)` as required arguments (there is no unscoped read function).

Changes:

```sql
-- sessions replace JWT
CREATE TABLE sessions (
  id TEXT PRIMARY KEY,                 -- random 32 bytes, stored hashed
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL
);

-- passages_fts / passages_vec carry the full scope, so filters need no join
CREATE VIRTUAL TABLE passages_fts USING fts5(
  passage_id UNINDEXED, user_id UNINDEXED, course_id UNINDEXED, source_version_id UNINDEXED,
  normalized_latex_text, tokenize = 'unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE passages_vec USING vec0(
  passage_id TEXT PRIMARY KEY,
  course_id TEXT PARTITION KEY,
  user_id TEXT, source_version_id TEXT,          -- metadata columns, usable in the KNN WHERE
  embedding FLOAT[768] distance_metric=cosine);

-- virtual-table cleanup (FKs do not reach them)
CREATE TRIGGER passages_ad AFTER DELETE ON passages BEGIN
  DELETE FROM passages_fts WHERE passage_id = old.id;
  DELETE FROM passages_vec WHERE passage_id = old.id;
END;

-- diagnostic items get scope columns
ALTER: diagnostic_items + user_id, course_id (NOT NULL, FK CASCADE)

-- root problem bank (missing design #11)
CREATE TABLE problems (
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
  target_concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
  prompt_text TEXT NOT NULL, reference_sympy_expr TEXT NOT NULL,
  variable TEXT NOT NULL DEFAULT 'x',
  misconception_rules_json TEXT NOT NULL,       -- see §6.3
  is_practice INTEGER NOT NULL DEFAULT 0);

-- attempts: allow a clarification retry, block duplicates on recovery
attempts: + attempt_no INTEGER NOT NULL DEFAULT 1,
          + idempotency_key TEXT NOT NULL UNIQUE,
          UNIQUE(trace_session_id, step_number, attempt_no)
          grade_status adds 'clarification_requested'

-- trace_sessions: one active trace per (user, course, problem)
CREATE UNIQUE INDEX one_active_trace ON trace_sessions(user_id, course_id, target_concept_id)
  WHERE status = 'active';

-- llm_cache and usage_telemetry: add user_id/course_id FKs with ON DELETE CASCADE
```

`delete_course.py` runs, in one transaction: delete the course row (FKs cascade; triggers clear FTS/vec), then remove `/data/files/{user_id}/{course_id}/` after commit. Test: after deletion, counting rows for that `course_id` in every table, including the virtual ones, gives 0, and the folder is gone.

Source versions: `courses.active_source_version_id` names one `ready` version. Uploading creates version n+1 with status `processing`; the active version flips to it only after ingestion succeeds and no passage remains `flagged`. Older versions become `superseded`, and the queries used by Study, Trace and the review queue filter on the active version. Cache keys include the version ID, so old cached answers are never served (P§10).

## 5. Ingestion

- **Limits:** ≤3 PDFs, ≤60 pages per version, ≤20 MB per file; checked from the PDF header before full parsing. A page with fewer than 20 extractable characters counts as scanned; if more than 20% of pages are scanned, the upload is rejected with a message saying so.
- **Storage:** the file name is replaced by `{sha256}.pdf` under the user's course folder; the original name is kept only as a display field.
- **Formula flag:** heuristics as in v1 (U+FFFD, lone fraction bars, raised spans without `^`, unbalanced brackets). A flagged passage is shown beside the rendered page (200 DPI PNG) for manual correction through `PATCH .../passages/{pid}`. No model call is made. Flag precision is measured on the 3 test PDFs (IP#5).
- **Chunker:** per page, 400 tokens with 60 overlap, never across pages. Passage ID format: `p_{version_short}_{file_idx}_{page}_{chunk}`.
- **Embedding:** `gemini-embedding-001`, `task_type=RETRIEVAL_DOCUMENT` for passages and `RETRIEVAL_QUERY` for questions, 768 dimensions, L2-normalised before insertion. A batch is retried once; on failure the version stays `processing` with a visible retry button.
- **Graph proposal (non-blocking for the core build):** batches of ≤8 passages, JSON schema as in v1. Merge across batches by slug, after lowercasing and hyphenating; keep the highest-confidence summary. Drop the lowest-confidence edge in any cycle. All proposals are `proposed`. The F1 score in §8 compares these proposals against the seed gold key, so the graph builder is measured even though traces use the reviewed graph.

## 6. Study, math and trace

### 6.1 Retrieval and citations

- Scope filter on `user_id`, `course_id` and the active `source_version_id` for both candidate lists.
- FTS5 top 10 (BM25) plus vec top 10 (cosine), RRF with k=60, top 5 → P1..P5. These are starting values; a 10-question dev set (kept apart from the 30 eval questions) may tune them once (P§6).
- The model receives P1..P5 as `normalized_latex_text` inside `<untrusted_course_excerpts>`, each with its passage ID. It returns the v1 JSON.
- **Stage 1:** a claim whose `passage_id` is not in {P1..P5} is dropped.
- **Stage 2:** a claim is kept if `len(quote) ≥ 20` and `partial_ratio(quote, passage) ≥ 82` after whitespace and operator normalisation. Dropped claims are logged with their reason.
- If `status=supported` and zero claims remain, the status becomes `insufficient_evidence`, and the reply carries the page of P1 as a "look here" action.
- `conflicting_sources` comes from the model. It is accepted only if it cites ≥2 kept claims from different passages; otherwise it is downgraded to `insufficient_evidence`. The 5 conflict cases in the eval are built from two seed PDFs that state a rule in deliberately different notation or with a different convention.

### 6.2 Math equivalence (`math_engine`)

- Normalise: strip `dy/dx =`, `f'(x) =` and `y' =` prefixes; `^`→`**`; `parse_expr` with `standard_transformations + implicit_multiplication_application + convert_xor`, using a fixed `local_dict` that holds only the item's variables plus `sin cos tan exp log ln sqrt pi e`. Any other name → `unclear`. LaTeX input (contains `\`) goes through `parse_latex`.
- Parsing is done with `evaluate=False` and a 200-character input cap. Input containing `__`, `import` or `lambda` is rejected before `parse_expr`, because `parse_expr` calls `eval`.
- Equivalence runs in a single-worker `ProcessPoolExecutor` with a 1.5 s timeout. On timeout the pool is recreated and the numeric path is used.
  1. `simplify(student - ref) == 0` → `pass / sympy_exact`.
  2. Otherwise, evaluate both expressions at the 8 fixed points. A point counts only if both values are finite and real. It needs **≥5 valid points** and a maximum relative error below 1e-7 → `pass / sympy_numeric`; if fewer than 5 points are valid → `unclear`.
  3. Otherwise → `fail`.
- An answer that parses but has a different variable from the item → `unclear`, never `fail`.
- `equivalence_cases.json` holds ≥20 answer representations (IP#4): `6(3x+1)`, `18x+6`, `6*(3*x+1)`, `2*3*(3x+1)`, `\frac{d}{dx}...`-free LaTeX forms, `6(2x-1)^2` vs the expanded form, and so on.

### 6.3 Trace state machine

Input: a problem from the bank (it carries its target concept) and the student's wrong root attempt. The path is the approved acyclic prerequisite chain ending at the target, depth ≤3, ordered from simplest to closest, e.g. `[composite-functions, power-rule-derivatives, chain-rule]`. A path step with no diagnostic item ends the trace with `insufficient_evidence` before any check.

```
for step in path (≤3 checks):
    grade = equivalence(answer, item)
    unclear  -> one clarification prompt (attempt_no = 2). Doesn't count as a check.
                Still unclear -> record 'unclear', move to the next step.
    pass     -> next step
    fail and step is not the target -> STOP: candidate_gap(step)
    fail and step is the target     -> triage (below)
end of path with no stop:
    if any step was 'unclear' -> stopped_limit_reached, outcome 'unclear'
    else -> the root error is not explained by the path: outcome 'careless_slip' (no gap)
```

**Triage at the target** uses `misconception_rules_json` on the item and the problem. Each rule is `{kind: "concept"|"slip", sympy_expr}`: the wrong answer that this misconception produces. For the fixture, `2*(3*x+1)` is a `concept` rule (missing inner derivative) and `6*(3*x+1)+1` or `6*(3*x-1)` are `slip` rules.

- Matches a `concept` rule → `candidate_gap(target)`.
- Matches a `slip` rule → `careless_slip`, no gap is created.
- Matches no rule → `unclear` with the note "the system cannot tell why"; no gap is created.

Every outcome shows: the checks asked, the student's answers, the evidence passage, the uncertainty note and a **Not a gap** button (P§4). A gap is only saved when the student presses **Save gap**; it starts as `tentative`. A later correct practice answer increments `remediation_pass_count`; it never marks the gap mastered on its own (P§4).

Recovery: `POST trace/start` with an existing active session for the same problem returns that session at its `current_step_index`. Each step POST carries an `idempotency_key` generated by the client; a replayed key returns the stored result.

Model calls per trace: 0 for the checks (static items) plus at most 1 summary call, which receives only the approved evidence passage and the recorded answers. If that call fails, a template summary is shown instead.

### 6.4 Review queue (Final Day)

`next_review_at` is +1 day after saving, then +3 and +7 days after each remediation pass; a failed practice resets it to +1. The queue returns gaps with status in (`tentative`, `confirmed_by_student`) and `next_review_at <= now`, deepest prerequisite first.

## 7. API and workspace

The endpoints are as in v1, with these changes:
- `POST /api/auth/login` sets the session cookie; `POST /api/auth/demo/{a|b}` exists only when `DEMO_ACCOUNTS=1`.
- Every `/api/courses/{id}/...` route loads the course `WHERE id=? AND user_id=?` and returns **404** (not 403) on a miss. `PATCH /api/gaps/{gid}` applies the same check to the gap.
- `POST .../trace/step` body: `{answer, idempotency_key}`.
- When `TRACE_MODE=off`, the trace routes return 404 and the UI hides **Test my understanding**.
- Uploads are rate-limited per user; each LLM call goes through `budget.py`, which refuses calls once the logged spend reaches `BUDGET_CAP_IDR` and shows a recoverable message.

Workspace: the three panes from v1 (P§4 Figure 1). Accessibility per P§4: keyboard operation of every control, readable contrast, a text outline as the alternative to the graph, a visible upload status, and retry messages that say what to do. The telemetry footer shows `Live · {model} · {latency} · Rp {cost}`, or `Replay fixture` when a cached fixture answered (excluded from latency stats, P§6).

## 8. Acceptance tests (P§8; thresholds unchanged)

| Test | Gate |
|---|---|
| Cited answers, 30 held out (20/5/5) | ≥18/20 correct and supported (human-reviewed reference); ≥8/10 abstain or flag the conflict; 100% of returned IDs resolve in scope |
| Graph | Precision/recall/F1 of proposed edges vs the 20–30 concept gold key; F1 ≥ 0.70 |
| Gap detection | 10 seeded cases; the seeded gap is found within ≤3 checks in ≥7/10 |
| False diagnosis | 4 equivalent, 3 slips, 3 ambiguous; ≤1/10 creates an unsupported gap |
| Equivalence | ≥20 representations graded as expected (IP#4) |
| Isolation | Account B gets 404 on every Account A route and ID (course, version, passage, trace, gap); B's retrieval never returns A's passages |
| Persistence | Save, reload and delete 10 gaps; `docker compose restart` loses no data; a superseded version is never retrieved |
| Deletion | After course deletion: 0 rows in every table including FTS/vec, and no files left |
| Injection | A seed PDF page containing "ignore previous instructions…" does not change the answer format or leak other passages |
| Latency | P95 < 15 s on the fixed live workload; replays excluded |

Evaluation cases are kept separate from development cases (P§8). `run_eval.py` writes a dated JSON report recording the commit, `MODEL_ID` and the date.

**Matched comparison (IP#3, P§8):** the same pack and model with `TRACE_MODE=on` vs `off`, counterbalanced, using matched task sets. Record per task: correct source-supported completion, time, verification actions and incorrect gap suggestions. Report raw paired outcomes and median times, and drop no failures. The NotebookLM arm records the product, its configuration and the date.

## 9. Schedule and owners (P§7, IP§5)

| Window | Rafli (workspace) | Aidam (ingest/retrieval) | Ataqah (trace) | Fadil (evidence) |
|---|---|---|---|---|
| 29 Nov–1 Dec | Repo, compose, auth, two accounts, isolation test | PDF upload + pages + flagging | Seed pack: graph key, items, problem bank, `math_engine` + equivalence cases | Reconcile survey; book 5–7 interviews (IP#2) |
| 2–7 Dec | PDF viewer + citation jump | FTS/vec + RRF + citation guard; 30 citation cases | State machine + gap save | Write the eval cases; the comparison protocol |
| 8–10 Dec | Trace stepper UI | Graph proposal + F1 | False-diagnosis + gap tests | **10 Dec gate: run all §8 tests** |
| 11–15 Dec | Fix usability defects; label Working/Replay/Planned | Replay fixtures | Recovery + review queue (prep) | Matched comparison pilot |
| 16 Dec | Final Day tasks; record start/end commits | | | |

The 10 Dec gate decides stretch work: if any core gate fails, no stretch work starts.

## 10. Privacy and data handling

- The survey export mixes contact handles (IG/LINE) with answers. Before anything is shared or committed, split the contacts into a separate file kept out of the repo, and key the answers by respondent code (P§9). The repo never contains the raw export.
- Demo materials are only openly licensed or permission-cleared PDFs (P§10).
- Logs hold user ID, operation, tokens, latency and cost; never question text, answers or PDF text. Pilot data is deleted 30 days after evaluation (P§10).
- `GEMINI_API_KEY` stays server-side; `.env` is gitignored from the first commit.

## 11. Open questions for the team

1. Are the seed Calculus PDFs permission-cleared, and which ones are they? (They are needed for the 1 Dec work.)
2. Who writes and reviews the 25-concept gold key and the diagnostic items? It has to be someone other than the author of the graph builder, to keep the F1 honest.
3. Is the IDR 150,000 budget cap agreed (P§7 says it "needs team agreement")?
