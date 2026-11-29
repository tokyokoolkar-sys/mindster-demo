import sys
from pathlib import Path

import pymupdf
import pytest

# pyproject.toml has no pytest pythonpath setting, so the backend root is added here.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.math_engine.equivalence import grade
from app.trace.state_machine import MAX_CHECKS, TraceItem, TraceState, start, submit
from seeds.build_fixture_pdf import build_pdf
from seeds.calculus_i_content import (
    DIAGNOSTIC_ITEMS,
    FALSE_DIAGNOSIS_CASES,
    GAP_CASES,
    PAGES,
    PROBLEMS,
    GapCase,
    FalseDiagnosisCase,
    validate,
)

PROBLEMS_BY_ID = {problem.id: problem for problem in PROBLEMS}


def _grade_status(raw: str, reference: str, variables: tuple[str, ...]) -> str:
    return grade(raw, reference, variables).status


def _trace_items(path: tuple[str, ...]) -> list[TraceItem]:
    items_by_concept = {item.concept_slug: item for item in DIAGNOSTIC_ITEMS}
    return [
        TraceItem(
            concept_id=slug,
            item_id=items_by_concept[slug].id,
            prompt_text=items_by_concept[slug].prompt_text,
            reference_expr=items_by_concept[slug].reference_expr,
            variables=items_by_concept[slug].variables,
            misconception_rules=items_by_concept[slug].misconception_rules,
        )
        for slug in path
    ]


def _run_trace(path: tuple[str, ...], answers: tuple[str, ...]) -> TraceState:
    state = start(_trace_items(path))
    for answer in answers:
        state = submit(state, answer, _grade_status)
    return state


def _run_gap_case(case: GapCase) -> TraceState:
    return _run_trace(case.path, case.answers)


def _run_false_case(case: FalseDiagnosisCase) -> TraceState:
    return _run_trace(case.path, (*case.prerequisite_answers, case.root_answer))


def test_seed_content_validates():
    assert validate() == []


def test_fixture_pdf_has_one_page_per_entry_and_keeps_key_text():
    doc = pymupdf.open(stream=build_pdf(), filetype="pdf")

    assert len(doc) == len(PAGES)
    assert "f'(g(x))" in doc[13].get_text()  # page 14
    assert "3x + 1" in doc[10].get_text()  # page 11


@pytest.mark.parametrize("case", GAP_CASES, ids=lambda case: case.id)
def test_gap_case_stops_at_expected_gap(case: GapCase):
    state = _run_gap_case(case)

    assert state.status != "active"
    assert state.outcome == "candidate_gap"
    assert state.gap_concept_id == case.expected_gap_slug
    assert len(state.history) <= MAX_CHECKS


@pytest.mark.parametrize("case", FALSE_DIAGNOSIS_CASES, ids=lambda case: case.id)
def test_false_diagnosis_case_gives_expected_outcome(case: FalseDiagnosisCase):
    problem = PROBLEMS_BY_ID[case.problem_id]

    if case.expected_outcome == "no_gap":
        assert _grade_status(case.root_answer, problem.reference_expr, problem.variables) == "pass"
    elif case.expected_outcome == "careless_slip":
        state = _run_false_case(case)
        assert state.outcome == "careless_slip"
        assert state.gap_concept_id is None
    else:
        assert case.expected_outcome == "unclear"
        assert _grade_status(case.root_answer, problem.reference_expr, problem.variables) == "unclear"


def test_gap_cases_and_false_diagnoses_meet_the_rate_targets():
    gap_passes = sum(
        1 for case in GAP_CASES if _run_gap_case(case).outcome == "candidate_gap"
    )
    false_gaps = sum(
        1 for case in FALSE_DIAGNOSIS_CASES if case.path and _run_false_case(case).outcome == "candidate_gap"
    )

    assert gap_passes >= 7
    assert false_gaps <= 1
