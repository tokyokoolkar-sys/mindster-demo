"""Prerequisite trace routes: a wrong root answer opens short checks along the approved path.

Every route is off when TRACE_MODE=off, so the feature can be switched off without a deploy.
"""

import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import ConnDep, CourseDep, SettingsDep, UserDep
from app.db.repository import _write_transaction, new_id
from app.math_engine.equivalence import grade
from app.trace import state_machine
from app.trace.paths import approved_path
from app.trace.state_machine import TraceItem, TraceState

CLARIFY_MESSAGE = "I could not read that answer. Write it as a single expression in x, e.g. 6(3x+1)."


def require_trace_mode(settings: SettingsDep) -> None:
    if not settings.trace_mode:
        raise HTTPException(status_code=404, detail="Not found.")


router = APIRouter(dependencies=[Depends(require_trace_mode)])


class StartRequest(BaseModel):
    problem_id: str
    root_answer: str = Field(min_length=1, max_length=200)


class StepRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def trace_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    state = TraceState.from_dict(json.loads(row["state_json"]))
    # Concept ids never reach the client: names replace them everywhere, including in notes.
    names = {
        concept["id"]: concept["name"]
        for concept in conn.execute(
            "SELECT id, name FROM concepts WHERE user_id = ? AND course_id = ? AND source_version_id = ?",
            (row["user_id"], row["course_id"], row["source_version_id"]),
        )
    }

    current = state.current_item()
    current_check = (
        {
            "concept_name": names[current.concept_id],
            "prompt_text": current.prompt_text,
            "is_clarification": state.attempt_no == 2,
        }
        if current is not None
        else None
    )

    gap = None
    practice_problem = None
    if state.gap_concept_id is not None:
        gap_item = next(item for item in state.path if item.concept_id == state.gap_concept_id)
        gap = {
            "concept_id": state.gap_concept_id,
            "concept_name": names[state.gap_concept_id],
            "evidence": _evidence_for_item(conn, row, gap_item),
        }
        practice_problem = _practice_problem(conn, row, state.gap_concept_id)

    return {
        "trace_id": row["id"],
        "status": row["status"],
        "outcome": state.outcome,
        "step_index": state.step_index,
        "total_steps": len(state.path),
        "attempt_no": state.attempt_no,
        "current_check": current_check,
        "history": [
            {"concept_name": names[record.concept_id], "answer": record.answer, "grade": record.grade}
            for record in state.history
        ],
        "gap": gap,
        "note": _replace_concept_ids(state.note, names),
        "practice_problem": practice_problem,
    }


def _replace_concept_ids(text: str | None, names: dict[str, str]) -> str | None:
    if text is None:
        return None
    # Longest ids first, so an id is never replaced inside a longer one.
    for concept_id in sorted(names, key=len, reverse=True):
        text = text.replace(concept_id, names[concept_id])
    return text


def _evidence_for_item(conn: sqlite3.Connection, row: sqlite3.Row, item: TraceItem) -> dict:
    evidence = conn.execute(
        "SELECT p.id, p.page_number, p.normalized_latex_text FROM diagnostic_items d "
        "JOIN passages p ON p.id = d.evidence_passage_id "
        "WHERE d.id = ? AND d.user_id = ? AND d.course_id = ?",
        (item.item_id, row["user_id"], row["course_id"]),
    ).fetchone()
    return {
        "passage_id": evidence["id"],
        "page_number": evidence["page_number"],
        "text": evidence["normalized_latex_text"],
    }


def _practice_problem(conn: sqlite3.Connection, row: sqlite3.Row, concept_id: str) -> dict | None:
    problem = conn.execute(
        "SELECT id, prompt_text FROM problems WHERE user_id = ? AND course_id = ? AND source_version_id = ? "
        "AND target_concept_id = ? AND is_practice = 1 ORDER BY id LIMIT 1",
        (row["user_id"], row["course_id"], row["source_version_id"], concept_id),
    ).fetchone()
    if problem is None:
        return None
    return {"id": problem["id"], "prompt_text": problem["prompt_text"]}


def _owned_trace(conn: sqlite3.Connection, user: sqlite3.Row, course: sqlite3.Row, trace_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM trace_sessions WHERE id = ? AND user_id = ? AND course_id = ?",
        (trace_id, user["id"], course["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="That check does not exist in this course. Start a new check from a problem.",
        )
    return row


def _lowest_difficulty_item(
    conn: sqlite3.Connection, user_id: str, course_id: str, version_id: str, concept_id: str
) -> TraceItem | None:
    row = conn.execute(
        "SELECT id, prompt_text, reference_sympy_expr, variables_json, misconception_rules_json "
        "FROM diagnostic_items WHERE concept_id = ? AND user_id = ? AND course_id = ? AND source_version_id = ? "
        "ORDER BY difficulty_rank, id LIMIT 1",
        (concept_id, user_id, course_id, version_id),
    ).fetchone()
    if row is None:
        return None
    return TraceItem(
        concept_id=concept_id,
        item_id=row["id"],
        prompt_text=row["prompt_text"],
        reference_expr=row["reference_sympy_expr"],
        variables=tuple(json.loads(row["variables_json"])),
        misconception_rules=tuple(
            state_machine.Rule.from_dict(rule) for rule in json.loads(row["misconception_rules_json"])
        ),
    )


@router.post("/{course_id}/trace/start")
def start_trace(
    body: StartRequest,
    response: Response,
    user: UserDep,
    course: CourseDep,
    conn: ConnDep,
) -> dict:
    version_id = course["active_source_version_id"]
    problem = conn.execute(
        "SELECT * FROM problems WHERE id = ? AND user_id = ? AND course_id = ? AND source_version_id = ?",
        (body.problem_id, user["id"], course["id"], version_id),
    ).fetchone()
    if problem is None:
        raise HTTPException(
            status_code=404,
            detail="That problem is not in this course. Pick one from the problem list.",
        )

    result = grade(
        body.root_answer,
        problem["reference_sympy_expr"],
        tuple(json.loads(problem["variables_json"])),
    )
    if result.status == "pass":
        return {"outcome": "correct", "trace": None}
    if result.status == "unclear":
        return {"outcome": "clarify", "message": CLARIFY_MESSAGE, "trace": None}

    with _write_transaction(conn):
        # A wrong answer that is already being checked gets that check back, not a second one.
        active = conn.execute(
            "SELECT * FROM trace_sessions WHERE user_id = ? AND course_id = ? AND problem_id = ? AND status = 'active'",
            (user["id"], course["id"], problem["id"]),
        ).fetchone()
        if active is not None:
            return {"outcome": "trace", "trace": trace_view(conn, active)}

        path_ids = approved_path(
            conn,
            user_id=user["id"],
            course_id=course["id"],
            version_id=version_id,
            target_concept_id=problem["target_concept_id"],
        )
        items = [
            _lowest_difficulty_item(conn, user["id"], course["id"], version_id, concept_id)
            for concept_id in path_ids
        ]
        # An empty path becomes a stopped trace with no checks, which start() builds from [None].
        state = state_machine.start(items or [None])

        trace_id = new_id("tr")
        conn.execute(
            "INSERT INTO trace_sessions (id, user_id, course_id, source_version_id, problem_id, "
            "target_concept_id, root_student_attempt, state_json, status, diagnosis_outcome) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                trace_id, user["id"], course["id"], version_id, problem["id"],
                problem["target_concept_id"], body.root_answer, json.dumps(state.to_dict()),
                state.status, state.outcome,
            ),
        )
        row = conn.execute(
            "SELECT * FROM trace_sessions WHERE id = ? AND user_id = ? AND course_id = ?",
            (trace_id, user["id"], course["id"]),
        ).fetchone()
        response.status_code = 201
        return {"outcome": "trace", "trace": trace_view(conn, row)}


@router.post("/{course_id}/trace/{trace_id}/step")
def submit_step(
    trace_id: str,
    body: StepRequest,
    user: UserDep,
    course: CourseDep,
    conn: ConnDep,
) -> dict:
    with _write_transaction(conn):
        row = _owned_trace(conn, user, course, trace_id)

        # A repeated submit (same key, same check) gets the current view back, so a retry is harmless.
        seen = conn.execute(
            "SELECT trace_session_id FROM attempts WHERE idempotency_key = ?", (body.idempotency_key,)
        ).fetchone()
        if seen is not None:
            if seen["trace_session_id"] != trace_id:
                raise HTTPException(
                    status_code=409,
                    detail="This step key was already used for a different check. Send the answer again with a new key.",
                )
            return trace_view(conn, row)

        if row["status"] != "active":
            raise HTTPException(status_code=409, detail="This check has already finished.")

        state = TraceState.from_dict(json.loads(row["state_json"]))
        item = state.current_item()
        if item is None:
            raise HTTPException(status_code=409, detail="This check has already finished.")

        # The attempt row records this grade, so the state and the row cannot disagree.
        result = grade(body.answer, item.reference_expr, item.variables)

        def grade_fn(raw: str, reference: str, variables: tuple[str, ...]) -> str:
            if raw == body.answer and reference == item.reference_expr:
                return result.status
            return grade(raw, reference, variables).status

        next_state = state_machine.submit(state, body.answer, grade_fn)

        # An unclear answer on the first attempt asks the student to clarify; the step does not advance.
        clarification = result.status == "unclear" and state.attempt_no == 1
        conn.execute(
            "INSERT INTO attempts (id, trace_session_id, user_id, course_id, concept_id, diagnostic_item_id, "
            "step_number, attempt_no, idempotency_key, student_raw_input, normalized_sympy_str, "
            "grade_status, grade_method) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id("at"), trace_id, user["id"], course["id"], item.concept_id, item.item_id,
                state.step_index + 1, state.attempt_no, body.idempotency_key, body.answer,
                result.normalized,
                "clarification_requested" if clarification else result.status,
                result.method,
            ),
        )
        conn.execute(
            "UPDATE trace_sessions SET state_json = ?, status = ?, diagnosis_outcome = ?, updated_at = datetime('now') "
            "WHERE id = ? AND user_id = ? AND course_id = ?",
            (
                json.dumps(next_state.to_dict()), next_state.status, next_state.outcome,
                trace_id, user["id"], course["id"],
            ),
        )
        updated = conn.execute(
            "SELECT * FROM trace_sessions WHERE id = ? AND user_id = ? AND course_id = ?",
            (trace_id, user["id"], course["id"]),
        ).fetchone()
        return trace_view(conn, updated)


@router.get("/{course_id}/trace/{trace_id}")
def get_trace(trace_id: str, user: UserDep, course: CourseDep, conn: ConnDep) -> dict:
    return trace_view(conn, _owned_trace(conn, user, course, trace_id))
