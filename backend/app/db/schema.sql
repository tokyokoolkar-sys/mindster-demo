-- Mindster schema v2 (see ../../../SPEC.md §4). Every row-owning table carries user_id + course_id.
-- Connection must set: PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;
-- and load sqlite-vec before running this script.

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    id_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS courses (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    code TEXT NOT NULL,
    active_source_version_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_courses_user ON courses(user_id);

CREATE TABLE IF NOT EXISTS source_versions (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('processing','needs_formula_review','ready','superseded')),
    total_pages INTEGER NOT NULL DEFAULT 0,
    total_concepts INTEGER NOT NULL DEFAULT 0,
    is_replay_fixture INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(course_id, version_number)
);

CREATE TABLE IF NOT EXISTS source_files (
    id TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS passages (
    id TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    source_file_id TEXT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    raw_text TEXT NOT NULL,
    normalized_latex_text TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    has_unreadable_formula INTEGER NOT NULL DEFAULT 0,
    formula_review_status TEXT NOT NULL DEFAULT 'ok' CHECK (formula_review_status IN ('ok','flagged','corrected')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_passages_scope ON passages(user_id, course_id, source_version_id, page_number);

CREATE VIRTUAL TABLE IF NOT EXISTS passages_fts USING fts5(
    passage_id UNINDEXED, user_id UNINDEXED, course_id UNINDEXED, source_version_id UNINDEXED,
    normalized_latex_text,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE IF NOT EXISTS passages_vec USING vec0(
    passage_id TEXT PRIMARY KEY,
    course_id TEXT PARTITION KEY,
    user_id TEXT,
    source_version_id TEXT,
    embedding FLOAT[768] distance_metric=cosine
);

-- Foreign keys do not reach virtual tables: clean them up explicitly.
CREATE TRIGGER IF NOT EXISTS passages_ad AFTER DELETE ON passages BEGIN
    DELETE FROM passages_fts WHERE passage_id = old.id;
    DELETE FROM passages_vec WHERE passage_id = old.id;
END;

CREATE TABLE IF NOT EXISTS concepts (
    id TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    summary TEXT NOT NULL,
    canonical_passage_id TEXT REFERENCES passages(id) ON DELETE SET NULL,
    review_status TEXT NOT NULL DEFAULT 'proposed' CHECK (review_status IN ('proposed','approved','rejected')),
    UNIQUE(source_version_id, slug)
);

CREATE TABLE IF NOT EXISTS prerequisite_edges (
    id TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    from_concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    to_concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    edge_type TEXT NOT NULL DEFAULT 'requires' CHECK (edge_type IN ('requires','reinforces')),
    evidence_passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
    confidence REAL NOT NULL DEFAULT 0.0,
    review_status TEXT NOT NULL DEFAULT 'proposed' CHECK (review_status IN ('proposed','approved','rejected')),
    reviewer_note TEXT,
    UNIQUE(source_version_id, from_concept_id, to_concept_id),
    CHECK (from_concept_id != to_concept_id)
);

CREATE TABLE IF NOT EXISTS diagnostic_items (
    id TEXT PRIMARY KEY,
    concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    difficulty_rank INTEGER NOT NULL DEFAULT 1,
    prompt_text TEXT NOT NULL,
    prompt_latex TEXT,
    reference_sympy_expr TEXT NOT NULL,
    variables_json TEXT NOT NULL DEFAULT '["x"]',
    misconception_rules_json TEXT NOT NULL DEFAULT '[]',  -- [{"kind":"concept"|"slip","sympy_expr":"..."}]
    evidence_passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
    is_reviewer_verified INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS problems (
    id TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    prompt_text TEXT NOT NULL,
    reference_sympy_expr TEXT NOT NULL,
    variables_json TEXT NOT NULL DEFAULT '["x"]',
    misconception_rules_json TEXT NOT NULL DEFAULT '[]',
    is_practice INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS trace_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
    target_concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    root_student_attempt TEXT NOT NULL,
    state_json TEXT NOT NULL,                    -- serialized TraceState
    status TEXT NOT NULL CHECK (status IN ('active','stopped_gap_found','stopped_limit_reached','stopped_slip_or_unclear','aborted')),
    diagnosis_outcome TEXT CHECK (diagnosis_outcome IN ('candidate_gap','careless_slip','unclear','insufficient_evidence')),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_trace ON trace_sessions(user_id, course_id, problem_id) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS attempts (
    id TEXT PRIMARY KEY,
    trace_session_id TEXT NOT NULL REFERENCES trace_sessions(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    diagnostic_item_id TEXT REFERENCES diagnostic_items(id) ON DELETE SET NULL,
    step_number INTEGER NOT NULL,
    attempt_no INTEGER NOT NULL DEFAULT 1,
    idempotency_key TEXT NOT NULL UNIQUE,
    student_raw_input TEXT NOT NULL,
    normalized_sympy_str TEXT,
    grade_status TEXT NOT NULL CHECK (grade_status IN ('pass','fail','unclear','clarification_requested','skipped')),
    grade_method TEXT NOT NULL CHECK (grade_method IN ('sympy_exact','sympy_numeric','llm_rubric','manual_review')),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(trace_session_id, step_number, attempt_no)
);

CREATE TABLE IF NOT EXISTS gaps (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    trace_session_id TEXT REFERENCES trace_sessions(id) ON DELETE SET NULL,
    evidence_passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'tentative' CHECK (status IN ('tentative','confirmed_by_student','rejected_by_student','remediated')),
    uncertainty_summary TEXT NOT NULL,
    next_review_at TEXT NOT NULL,
    remediation_pass_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_gaps_review_queue ON gaps(user_id, course_id, status, next_review_at);

CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id TEXT REFERENCES courses(id) ON DELETE CASCADE,
    operation TEXT NOT NULL,
    model_id TEXT NOT NULL,
    response_json TEXT NOT NULL,
    is_replay_fixture INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS usage_telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id TEXT REFERENCES courses(id) ON DELETE CASCADE,
    operation TEXT NOT NULL,
    model_id TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    embedding_tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    estimated_cost_idr REAL NOT NULL DEFAULT 0.0,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Course outline for the sidebar: chapters, and the materials filed under them. A material is a lecture,
-- a note, an assignment or a study pack. origin says where it came from (official LMS, the student's own,
-- another source); synced marks an LMS item kept up to date; is_new marks one the student has not opened.
-- source_file_id links a material to an uploaded PDF; page_from is where it starts in that PDF (or in the
-- course's first file when there is no link). is_demo marks seeded example rows.
CREATE TABLE IF NOT EXISTS course_chapters (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    title TEXT NOT NULL,
    page_from INTEGER,
    page_to INTEGER,
    UNIQUE(course_id, number)
);

CREATE TABLE IF NOT EXISTS course_materials (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chapter_id TEXT REFERENCES course_chapters(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('slides','doc','assignment','pack')),
    origin TEXT NOT NULL CHECK (origin IN ('lms','mine','other')),
    synced INTEGER NOT NULL DEFAULT 0,
    is_new INTEGER NOT NULL DEFAULT 0,
    source_file_id TEXT REFERENCES source_files(id) ON DELETE SET NULL,
    page_from INTEGER,
    is_demo INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_materials_course ON course_materials(course_id, user_id);
