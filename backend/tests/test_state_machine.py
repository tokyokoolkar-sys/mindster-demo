import itertools
import json
import sys
from pathlib import Path

import pytest

# pyproject.toml has no pytest pythonpath setting, so the backend root is added here.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.trace.state_machine import MAX_CHECKS, Rule, TraceItem, TraceState, start, submit


def fake_grade(answer: str, reference: str, variables: tuple[str, ...]) -> str:
    if "?" in answer:
        return "unclear"
    return "pass" if answer.replace(" ", "") == reference.replace(" ", "") else "fail"


COMPOSITE = TraceItem(
    concept_id="composite-functions",
    item_id="cf-1",
    prompt_text="Simplify f(g(x)) for f(u)=3u and g(x)=x+1/3.",
    reference_expr="3x+1",
)
POWER = TraceItem(
    concept_id="power-rule-derivatives",
    item_id="prd-1",
    prompt_text="Differentiate 3x.",
    reference_expr="3",
)
CHAIN = TraceItem(
    concept_id="chain-rule",
    item_id="cr-1",
    prompt_text="Differentiate (3x+1)^2.",
    reference_expr="6(3x+1)",
    misconception_rules=(Rule("concept", "2(3x+1)"), Rule("slip", "6(3x-1)")),
)
PATH = [COMPOSITE, POWER, CHAIN]


def run(answers: list[str], path: list[TraceItem | None] = PATH) -> TraceState:
    state = start(list(path))
    for answer in answers:
        state = submit(state, answer, fake_grade)
    return state


def assert_invariants(state: TraceState) -> None:
    if state.gap_concept_id is not None:
        assert state.outcome == "candidate_gap"
    assert (state.outcome == "candidate_gap") == (state.gap_concept_id is not None)
    assert sum(1 for record in state.history if record.attempt_no == 1) <= len(PATH)
    assert sum(1 for record in state.history if record.attempt_no == 1) <= MAX_CHECKS
    if state.status != "active":
        assert state.note is not None


def test_concept_misconception_at_target_gives_candidate_gap_at_chain_rule():
    state = run(["3x+1", "3", "2(3x+1)"])

    assert state.status == "stopped_gap_found"
    assert state.outcome == "candidate_gap"
    assert state.gap_concept_id == "chain-rule"
    assert state.note is not None


def test_slip_misconception_at_target_is_careless_slip_with_no_gap():
    state = run(["3x+1", "3", "6(3x-1)"])

    assert state.status == "stopped_slip_or_unclear"
    assert state.outcome == "careless_slip"
    assert state.gap_concept_id is None
    assert state.note == "Looks like a calculation slip, not a missing concept."


def test_unmatched_wrong_answer_at_target_is_unclear_with_no_gap():
    state = run(["3x+1", "3", "7"])

    assert state.status == "stopped_slip_or_unclear"
    assert state.outcome == "unclear"
    assert state.gap_concept_id is None
    assert state.note == "The system cannot tell why this answer is wrong."


def test_wrong_answer_at_first_step_gives_candidate_gap_after_one_step():
    state = run(["x"])

    assert state.status == "stopped_gap_found"
    assert state.outcome == "candidate_gap"
    assert state.gap_concept_id == "composite-functions"
    assert len(state.history) == 1


def test_wrong_answer_at_middle_step_gives_candidate_gap_there():
    state = run(["3x+1", "2"])

    assert state.status == "stopped_gap_found"
    assert state.outcome == "candidate_gap"
    assert state.gap_concept_id == "power-rule-derivatives"
    assert len(state.history) == 2


def test_all_checks_passed_is_careless_slip():
    state = run(["3x+1", "3", "6(3x+1)"])

    assert state.status == "stopped_slip_or_unclear"
    assert state.outcome == "careless_slip"
    assert state.gap_concept_id is None
    assert state.note == "All checks passed, so the original mistake is probably a slip rather than a missing prerequisite."


def test_one_clarification_request_does_not_use_up_the_check():
    state = start(list(PATH))
    state = submit(state, "?", fake_grade)

    assert state.status == "active"
    assert state.step_index == 0
    assert state.attempt_no == 2

    state = submit(state, "3x+1", fake_grade)
    assert state.step_index == 1
    assert state.attempt_no == 1

    state = run(["?", "3x+1", "3", "6(3x+1)"])
    assert state.status == "stopped_slip_or_unclear"
    assert state.outcome == "careless_slip"
    assert state.gap_concept_id is None
    assert [record.attempt_no for record in state.history] == [1, 2, 1, 1]


def test_two_unclear_answers_on_one_step_end_as_limit_reached_with_no_gap():
    state = run(["?", "?", "3", "6(3x+1)"])

    assert state.status == "stopped_limit_reached"
    assert state.outcome == "unclear"
    assert state.gap_concept_id is None
    assert state.unclear_steps == [0]
    assert "composite-functions" in state.note


def test_start_with_none_element_stops_with_insufficient_evidence():
    state = start([COMPOSITE, None, CHAIN])

    assert state.status == "stopped_slip_or_unclear"
    assert state.outcome == "insufficient_evidence"
    assert state.note == "No reviewed check exists for one of the concepts on this path."
    assert state.path == [COMPOSITE, CHAIN]
    assert state.current_item() is None


def test_start_with_empty_path_raises():
    with pytest.raises(ValueError):
        start([])


def test_start_with_more_than_max_checks_raises():
    extra = TraceItem(concept_id="extra", item_id="x-1", prompt_text="?", reference_expr="0")
    with pytest.raises(ValueError):
        start([COMPOSITE, POWER, CHAIN, extra])


def test_start_with_duplicate_concept_raises():
    with pytest.raises(ValueError):
        start([COMPOSITE, COMPOSITE])


def test_submit_on_stopped_state_raises():
    state = run(["x"])

    with pytest.raises(ValueError):
        submit(state, "3x+1", fake_grade)


@pytest.mark.parametrize(
    "answers",
    [
        ["?"],  # clarification
        ["3x+1"],  # advance
        ["x"],  # stop
    ],
)
def test_submit_does_not_mutate_input_state(answers):
    state = start(list(PATH))
    before = state.to_dict()

    result = submit(state, answers[0], fake_grade)

    assert state.to_dict() == before
    assert result is not state


def test_round_trip_mid_trace_then_continue_matches_original():
    state = run(["3x+1", "?"])
    assert state.attempt_no == 2
    assert len(state.history) == 2

    restored = TraceState.from_dict(json.loads(json.dumps(state.to_dict())))

    assert restored == state
    assert restored.to_dict() == state.to_dict()
    assert restored.path[2].misconception_rules == CHAIN.misconception_rules
    assert isinstance(restored.path[2].variables, tuple)

    continued_original = run(["3x+1", "?", "3", "2(3x+1)"])
    continued_restored = restored
    for answer in ["3", "2(3x+1)"]:
        continued_restored = submit(continued_restored, answer, fake_grade)

    assert continued_restored.to_dict() == continued_original.to_dict()
    assert continued_restored.outcome == "candidate_gap"
    assert continued_restored.gap_concept_id == "chain-rule"


def test_property_every_answer_sequence_keeps_invariants():
    options = ["pass-answer", "wrong", "?"]

    for sequence in itertools.product(options, repeat=6):
        state = start(list(PATH))
        assert_invariants(state)
        for option in sequence:
            if state.status != "active":
                break
            item = state.current_item()
            answer = item.reference_expr if option == "pass-answer" else option
            state = submit(state, answer, fake_grade)
            assert_invariants(state)
