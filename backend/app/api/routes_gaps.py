"""Saved gaps: a suggested gap from a trace becomes a review item the student can confirm, reject or practise."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.api.deps import ConnDep, CourseDep, UserDep
from app.api.routes_trace import trace_view
from app.db.repository import _write_transaction, new_id
from app.trace.gap_scheduler import REMEDIATED_AFTER, next_review_after
from app.trace.state_machine import TraceState

router = APIRouter()


class SaveGapRequest(BaseModel):
    trace_id: str


class GapActionRequest(BaseModel):
    action: Literal["confirm", "reject", "practice_pass", "practice_fail"]


def _db_time(moment: datetime) -> str:
    # Stored as UTC text in the same format as datetime('now'), so SQL comparisons work.
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _gap_view(conn: sqlite3.Connection, user_id: str, gap_id: str) -> dict:
    row = conn.execute(
        "SELECT g.id, g.concept_id, c.name AS concept_name, g.status, g.uncertainty_summary, "
        "g.next_review_at, g.remediation_pass_count, p.page_number AS evidence_page "
        "FROM gaps g JOIN concepts c ON c.id = g.concept_id "
        "JOIN passages p ON p.id = g.evidence_passage_id WHERE g.id = ? AND g.user_id = ?",
        (gap_id, user_id),
    ).fetchone()
    return {
        "id": row["id"],
        "concept_id": row["concept_id"],
        "concept_name": row["concept_name"],
        "status": row["status"],
        "uncertainty_summary": row["uncertainty_summary"],
        "next_review_at": row["next_review_at"],
        "remediation_pass_count": row["remediation_pass_count"],
        "evidence_page": row["evidence_page"],
    }


@router.post("/courses/{course_id}/gaps")
def save_gap(body: SaveGapRequest, response: Response, user: UserDep, course: CourseDep, conn: ConnDep) -> dict:
    with _write_transaction(conn):
        trace = conn.execute(
            "SELECT * FROM trace_sessions WHERE id = ? AND user_id = ? AND course_id = ?",
            (body.trace_id, user["id"], course["id"]),
        ).fetchone()
        if trace is None:
            raise HTTPException(
                status_code=404,
                detail="That check does not exist in this course. Start a new check from a problem.",
            )
        if trace["diagnosis_outcome"] != "candidate_gap":
            raise HTTPException(status_code=409, detail="Only a suggested gap can be saved.")

        # Saving twice returns the gap already saved for this trace.
        existing = conn.execute(
            "SELECT id FROM gaps WHERE trace_session_id = ? AND user_id = ? AND course_id = ?",
            (trace["id"], user["id"], course["id"]),
        ).fetchone()
        if existing is not None:
            return _gap_view(conn, user["id"], existing["id"])

        state = TraceState.from_dict(json.loads(trace["state_json"]))
        gap_item = next(item for item in state.path if item.concept_id == state.gap_concept_id)
        evidence = conn.execute(
            "SELECT evidence_passage_id FROM diagnostic_items WHERE id = ? AND user_id = ? AND course_id = ?",
            (gap_item.item_id, user["id"], course["id"]),
        ).fetchone()
        now = datetime.now(UTC)
        next_review_at, _ = next_review_after("saved", 0, now)

        gap_id = new_id("gp")
        conn.execute(
            "INSERT INTO gaps (id, user_id, course_id, source_version_id, concept_id, trace_session_id, "
            "evidence_passage_id, status, uncertainty_summary, next_review_at, remediation_pass_count) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'tentative', ?, ?, 0)",
            (
                gap_id, user["id"], course["id"], trace["source_version_id"], gap_item.concept_id,
                trace["id"], evidence["evidence_passage_id"], trace_view(conn, trace)["note"],
                _db_time(next_review_at),
            ),
        )
        response.status_code = 201
        return _gap_view(conn, user["id"], gap_id)


@router.get("/courses/{course_id}/gaps")
def list_gaps(user: UserDep, course: CourseDep, conn: ConnDep) -> list[dict]:
    rows = conn.execute(
        "SELECT id FROM gaps WHERE user_id = ? AND course_id = ? ORDER BY created_at, id",
        (user["id"], course["id"]),
    ).fetchall()
    return [_gap_view(conn, user["id"], row["id"]) for row in rows]


@router.get("/courses/{course_id}/review-queue")
def review_queue(user: UserDep, course: CourseDep, conn: ConnDep) -> list[dict]:
    rows = conn.execute(
        "SELECT id FROM gaps WHERE user_id = ? AND course_id = ? "
        "AND status IN ('tentative', 'confirmed_by_student') AND next_review_at <= datetime('now') "
        "ORDER BY next_review_at, id",
        (user["id"], course["id"]),
    ).fetchall()
    return [_gap_view(conn, user["id"], row["id"]) for row in rows]


@router.patch("/gaps/{gap_id}")
def update_gap(gap_id: str, body: GapActionRequest, user: UserDep, conn: ConnDep) -> dict:
    with _write_transaction(conn):
        gap = conn.execute(
            "SELECT * FROM gaps WHERE id = ? AND user_id = ?", (gap_id, user["id"])
        ).fetchone()
        if gap is None:
            raise HTTPException(
                status_code=404,
                detail="That gap does not exist. Refresh your saved gaps and try again.",
            )

        status = gap["status"]
        next_review_at = gap["next_review_at"]
        pass_count = gap["remediation_pass_count"]
        if body.action == "confirm":
            status = "confirmed_by_student"
        elif body.action == "reject":
            status = "rejected_by_student"
        else:
            if status == "rejected_by_student":
                raise HTTPException(
                    status_code=409,
                    detail="This gap was rejected, so it cannot be practised. Confirm it first if you want to practise it.",
                )
            moment, pass_count = next_review_after(body.action, pass_count, datetime.now(UTC))
            next_review_at = _db_time(moment)
            if body.action == "practice_pass" and pass_count >= REMEDIATED_AFTER:
                status = "remediated"

        conn.execute(
            "UPDATE gaps SET status = ?, next_review_at = ?, remediation_pass_count = ?, "
            "updated_at = datetime('now') WHERE id = ? AND user_id = ? AND course_id = ?",
            (status, next_review_at, pass_count, gap_id, user["id"], gap["course_id"]),
        )
        return _gap_view(conn, user["id"], gap_id)
