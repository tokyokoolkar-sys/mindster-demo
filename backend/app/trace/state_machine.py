"""Prerequisite trace state machine for the Calculus study app.

Pure logic: no database, no network, no I/O. The caller supplies the grader.

A root problem was answered wrong. The trace asks up to MAX_CHECKS short checks
along a reviewed prerequisite path, ordered simplest first with the target
concept last. It stops at a plausible gap and never claims certainty.
"""

import copy
from dataclasses import asdict, dataclass, field
from collections.abc import Sequence
from typing import Callable, Literal

GradeFn = Callable[[str, str, tuple[str, ...]], str]  # (raw_answer, reference_expr, variables) -> "pass"|"fail"|"unclear"

MAX_CHECKS = 3


@dataclass(frozen=True)
class Rule:
    kind: Literal["concept", "slip"]
    sympy_expr: str  # the wrong answer this misconception produces

    def to_dict(self) -> dict:
        return {"kind": self.kind, "sympy_expr": self.sympy_expr}

    @staticmethod
    def from_dict(d: dict) -> "Rule":
        return Rule(kind=d["kind"], sympy_expr=d["sympy_expr"])


@dataclass(frozen=True)
class TraceItem:
    concept_id: str
    item_id: str
    prompt_text: str
    reference_expr: str
    variables: tuple[str, ...] = ("x",)
    misconception_rules: tuple[Rule, ...] = ()

    def to_dict(self) -> dict:
        return {
            "concept_id": self.concept_id,
            "item_id": self.item_id,
            "prompt_text": self.prompt_text,
            "reference_expr": self.reference_expr,
            "variables": list(self.variables),
            "misconception_rules": [rule.to_dict() for rule in self.misconception_rules],
        }

    @staticmethod
    def from_dict(d: dict) -> "TraceItem":
        return TraceItem(
            concept_id=d["concept_id"],
            item_id=d["item_id"],
            prompt_text=d["prompt_text"],
            reference_expr=d["reference_expr"],
            variables=tuple(d["variables"]),
            misconception_rules=tuple(Rule.from_dict(r) for r in d["misconception_rules"]),
        )


@dataclass
class StepRecord:
    step_index: int
    attempt_no: int
    concept_id: str
    answer: str
    grade: str  # "pass"|"fail"|"unclear"


@dataclass
class TraceState:
    path: list[TraceItem]
    step_index: int = 0
    attempt_no: int = 1
    status: str = "active"  # active | stopped_gap_found | stopped_limit_reached | stopped_slip_or_unclear
    outcome: str | None = None  # candidate_gap | careless_slip | unclear | insufficient_evidence
    gap_concept_id: str | None = None
    note: str | None = None  # human-readable uncertainty note, always set when status != active
    unclear_steps: list[int] = field(default_factory=list)
    history: list[StepRecord] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "path": [item.to_dict() for item in self.path],
            "step_index": self.step_index,
            "attempt_no": self.attempt_no,
            "status": self.status,
            "outcome": self.outcome,
            "gap_concept_id": self.gap_concept_id,
            "note": self.note,
            "unclear_steps": list(self.unclear_steps),
            "history": [asdict(record) for record in self.history],
        }

    @staticmethod
    def from_dict(d: dict) -> "TraceState":
        return TraceState(
            path=[TraceItem.from_dict(item) for item in d["path"]],
            step_index=d["step_index"],
            attempt_no=d["attempt_no"],
            status=d["status"],
            outcome=d["outcome"],
            gap_concept_id=d["gap_concept_id"],
            note=d["note"],
            unclear_steps=list(d["unclear_steps"]),
            history=[StepRecord(**record) for record in d["history"]],
        )

    def current_item(self) -> TraceItem | None:
        if self.status != "active" or self.step_index >= len(self.path):
            return None
        return self.path[self.step_index]


def start(path: Sequence[TraceItem | None]) -> TraceState:
    if len(path) == 0 or len(path) > MAX_CHECKS:
        raise ValueError(f"A trace path needs 1 to {MAX_CHECKS} checks, got {len(path)}.")

    kept = [item for item in path if item is not None]
    concept_ids = [item.concept_id for item in kept]
    if len(set(concept_ids)) != len(concept_ids):
        raise ValueError("A trace path must not repeat a concept_id.")

    if len(kept) != len(path):
        return TraceState(
            path=kept,
            status="stopped_slip_or_unclear",
            outcome="insufficient_evidence",
            note="No reviewed check exists for one of the concepts on this path.",
        )

    return TraceState(path=kept)


def submit(state: TraceState, answer: str, grade_fn: GradeFn) -> TraceState:
    if state.status != "active":
        raise ValueError("Cannot submit to a trace that has already stopped.")

    s = copy.deepcopy(state)
    item = s.path[s.step_index]
    is_target = s.step_index == len(s.path) - 1
    attempt_no = s.attempt_no

    grade = grade_fn(answer, item.reference_expr, item.variables)
    s.history.append(StepRecord(s.step_index, attempt_no, item.concept_id, answer, grade))

    if grade == "unclear":
        if s.attempt_no == 1:
            s.attempt_no = 2
            return s
        s.unclear_steps.append(s.step_index)
        return _advance(s)

    if grade == "pass":
        return _advance(s)

    if grade != "fail":
        raise ValueError(f"grade_fn returned an unknown grade: {grade!r}")

    if not is_target:
        s.status = "stopped_gap_found"
        s.outcome = "candidate_gap"
        s.gap_concept_id = item.concept_id
        s.note = f"The check on {item.concept_id} was not passed; this suggests, but does not prove, a gap there."
        return s

    return _triage_target(s, item, answer, grade_fn)


def _triage_target(s: TraceState, item: TraceItem, answer: str, grade_fn: GradeFn) -> TraceState:
    matched: Rule | None = None
    for rule in item.misconception_rules:
        if grade_fn(answer, rule.sympy_expr, item.variables) == "pass":
            matched = rule
            break

    if matched is None:
        s.status = "stopped_slip_or_unclear"
        s.outcome = "unclear"
        s.gap_concept_id = None
        s.note = "The system cannot tell why this answer is wrong."
    elif matched.kind == "concept":
        s.status = "stopped_gap_found"
        s.outcome = "candidate_gap"
        s.gap_concept_id = item.concept_id
        s.note = (
            f"The earlier checks did not show a gap, and the answer matches a known misconception "
            f"for {item.concept_id}; this suggests, but does not prove, a gap there."
        )
    else:
        s.status = "stopped_slip_or_unclear"
        s.outcome = "careless_slip"
        s.gap_concept_id = None
        s.note = "Looks like a calculation slip, not a missing concept."
    return s


def _advance(s: TraceState) -> TraceState:
    s.step_index += 1
    s.attempt_no = 1
    if s.step_index == len(s.path):
        if s.unclear_steps:
            names = ", ".join(s.path[i].concept_id for i in s.unclear_steps)
            s.status = "stopped_limit_reached"
            s.outcome = "unclear"
            s.note = f"The checks on {names} stayed unclear after a clarification, so the trace cannot tell whether a gap exists there."
        else:
            s.status = "stopped_slip_or_unclear"
            s.outcome = "careless_slip"
            s.note = "All checks passed, so the original mistake is probably a slip rather than a missing prerequisite."
    return s
