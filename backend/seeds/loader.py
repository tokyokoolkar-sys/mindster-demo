"""Loads the Calculus I seed pack into the database for one user.

The pack is the lecture-notes fixture PDF plus the reviewed concepts, prerequisite
edges, diagnostic items and problems from calculus_i_content. Every row is written
as approved, so the trace can use it without a review step.
"""

import json
import sqlite3
from dataclasses import dataclass

from app.db import repository
from app.db.delete_course import delete_course
from app.ingestion.ingest import EmbedFn, ingest_upload
from app.trace.paths import approved_path
from seeds.build_fixture_pdf import build_pdf
from seeds.calculus_i_content import CONCEPTS, DIAGNOSTIC_ITEMS, EDGES, PROBLEMS

PDF_FILENAME = "calculus_i_notes.pdf"


@dataclass(frozen=True)
class SeedResult:
    course_id: str
    version_id: str
    concept_ids: dict[str, str]  # slug -> concept id
    item_ids: dict[str, str]  # diagnostic item seed id -> db id
    problem_ids: dict[str, str]  # problem seed id -> db id


def load_calculus_pack(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    data_root: str,
    embed_fn: EmbedFn | None = None,
    title: str = "Calculus I",
    code: str = "MATH101-CALC1",
) -> SeedResult:
    course_id = repository.create_course(conn, user_id, title, code)
    try:
        ingested = ingest_upload(
            conn,
            user_id=user_id,
            course_id=course_id,
            files=[(PDF_FILENAME, build_pdf())],
            data_root=data_root,
            embed_fn=embed_fn,
        )
        status = conn.execute(
            "SELECT status FROM source_versions WHERE id = ? AND user_id = ? AND course_id = ?",
            (ingested.version_id, user_id, course_id),
        ).fetchone()
        if status is None or status["status"] != "ready":
            state = "missing" if status is None else status["status"]
            raise RuntimeError(f"seed fixture version is {state!r}, expected 'ready'")
        return _insert_pack(conn, user_id=user_id, course_id=course_id, version_id=ingested.version_id)
    except BaseException:
        # A half-loaded course is useless, so the course and its files go with the failure.
        delete_course(conn, user_id, course_id, data_root)
        raise


def _insert_pack(conn: sqlite3.Connection, *, user_id: str, course_id: str, version_id: str) -> SeedResult:
    concept_ids = {concept.slug: repository.new_id("cn") for concept in CONCEPTS}
    item_ids = {item.id: repository.new_id("di") for item in DIAGNOSTIC_ITEMS}
    problem_ids = {problem.id: repository.new_id("pb") for problem in PROBLEMS}
    evidence: dict[int, str] = {}

    def evidence_page(page_number: int) -> str:
        if page_number not in evidence:
            row = conn.execute(
                "SELECT id FROM passages WHERE user_id = ? AND course_id = ? AND source_version_id = ? "
                "AND page_number = ? ORDER BY chunk_index LIMIT 1",
                (user_id, course_id, version_id, page_number),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"no passage on page {page_number} of source version {version_id!r}")
            evidence[page_number] = row["id"]
        return evidence[page_number]

    # BEGIN IMMEDIATE takes the write lock up front, as repository._write_transaction does.
    conn.execute("BEGIN IMMEDIATE")
    try:
        for concept in CONCEPTS:
            conn.execute(
                "INSERT INTO concepts (id, source_version_id, course_id, user_id, slug, name, summary, "
                "canonical_passage_id, review_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'approved')",
                (
                    concept_ids[concept.slug], version_id, course_id, user_id,
                    concept.slug, concept.name, concept.summary, evidence_page(concept.page),
                ),
            )

        for edge in EDGES:
            conn.execute(
                "INSERT INTO prerequisite_edges (id, source_version_id, course_id, user_id, from_concept_id, "
                "to_concept_id, edge_type, evidence_passage_id, confidence, review_status) "
                "VALUES (?, ?, ?, ?, ?, ?, 'requires', ?, ?, 'approved')",
                (
                    repository.new_id("pe"), version_id, course_id, user_id,
                    concept_ids[edge.from_slug], concept_ids[edge.to_slug],
                    evidence_page(edge.evidence_page), edge.confidence,
                ),
            )

        for item in DIAGNOSTIC_ITEMS:
            conn.execute(
                "INSERT INTO diagnostic_items (id, concept_id, source_version_id, course_id, user_id, "
                "difficulty_rank, prompt_text, reference_sympy_expr, variables_json, misconception_rules_json, "
                "evidence_passage_id, is_reviewer_verified) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, 1)",
                (
                    item_ids[item.id], concept_ids[item.concept_slug], version_id, course_id, user_id,
                    item.prompt_text, item.reference_expr, json.dumps(list(item.variables)),
                    json.dumps([rule.to_dict() for rule in item.misconception_rules]),
                    evidence_page(item.evidence_page),
                ),
            )

        for problem in PROBLEMS:
            conn.execute(
                "INSERT INTO problems (id, source_version_id, course_id, user_id, target_concept_id, "
                "prompt_text, reference_sympy_expr, variables_json, misconception_rules_json, is_practice) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    problem_ids[problem.id], version_id, course_id, user_id,
                    concept_ids[problem.target_slug], problem.prompt_text, problem.reference_expr,
                    json.dumps(list(problem.variables)),
                    json.dumps([rule.to_dict() for rule in problem.misconception_rules]),
                    int(problem.is_practice),
                ),
            )

        conn.execute(
            "UPDATE source_versions SET total_concepts = ? WHERE id = ? AND user_id = ? AND course_id = ?",
            (len(CONCEPTS), version_id, user_id, course_id),
        )
    except BaseException:
        conn.rollback()
        raise
    conn.commit()

    return SeedResult(
        course_id=course_id,
        version_id=version_id,
        concept_ids=concept_ids,
        item_ids=item_ids,
        problem_ids=problem_ids,
    )
