import time
from concurrent.futures import Future

import pytest

from app.math_engine import equivalence
from app.math_engine.equivalence import grade
from app.math_engine.normalizer import parse_answer


@pytest.mark.parametrize(
    ("raw", "reference"),
    [
        ("6(3x+1)", "6*(3*x+1)"),
        ("18x+6", "6*(3*x+1)"),
        ("6*(3*x+1)", "6*(3*x+1)"),
        ("2*3*(3x+1)", "6*(3*x+1)"),
        ("dy/dx = 18x + 6", "6*(3*x+1)"),
        ("y' = 6(3x+1)", "6*(3*x+1)"),
        ("6(2x-1)^2", "6*(2*x-1)**2"),
        ("24x^2-24x+6", "6*(2*x-1)**2"),
        ("3x+1", "3*x+1"),
        ("1+3x", "3*x+1"),
        ("3", "3"),
        ("\\frac{6}{1}(3x+1)", "6*(3*x+1)"),
        ("2 sin(x) cos(x)", "sin(2*x)"),
        ("1/(2 sqrt(x))", "1/(2*sqrt(x))"),
        ("2(3x+1)·3", "6*(3*x+1)"),
        ("log(x)", "log(x)"),
    ],
)
def test_equivalent_answer_passes(raw, reference):
    assert grade(raw, reference).status == "pass"


@pytest.mark.parametrize(
    ("raw", "reference"),
    [
        ("2(3x+1)", "6*(3*x+1)"),
        ("6(3x-1)", "6*(3*x+1)"),
        ("18x+7", "6*(3*x+1)"),
        ("3(2x-1)^2", "6*(2*x-1)**2"),
        ("3x", "3*x+1"),
    ],
)
def test_wrong_answer_fails(raw, reference):
    assert grade(raw, reference).status == "fail"


@pytest.mark.parametrize(
    ("raw", "reference"),
    [
        ("", "3"),
        ("6(3y+1)", "6*(3*x+1)"),
        ("__import__('os')", "3"),
        ("x = = 3", "3"),
        ("a" * 201, "3"),
    ],
)
def test_unparseable_answer_is_unclear_never_fail(raw, reference):
    result = grade(raw, reference)
    assert result.status == "unclear"
    assert result.method == "manual_review"
    assert result.normalized is None


@pytest.mark.parametrize("raw", ["2^10^10", "9^999", "x^1000", "10000000x"])
def test_oversized_power_is_rejected_quickly(raw):
    started = time.perf_counter()
    result = grade(raw, "3*x")
    elapsed = time.perf_counter() - started

    assert result.status == "unclear"
    assert result.reason == "too large"
    assert elapsed < 2


@pytest.mark.parametrize("raw", ["(x+1)^2", "x^3", "2^5"])
def test_small_power_still_parses(raw):
    assert parse_answer(raw).reason is None


@pytest.mark.parametrize(
    "raw",
    [")(", "**", "x^^2", "\\frac{", "sin(", "1/0", "zoo", "nan", "x" * 3, "∞"],
)
def test_junk_input_never_raises(raw):
    result = grade(raw, "3*x")
    assert result.status in ("pass", "fail", "unclear")


def test_timeout_still_returns_a_verdict():
    result = grade("(x+1)**40 - (x+1)**40 + 3x", "3*x", timeout_s=0.001)
    assert result.status == "pass"


class _HungPool:
    # Stands in for a pool whose simplify never returns.
    _processes = None

    def __init__(self):
        self.shutdown_args = None

    def submit(self, fn, *args):
        return Future()

    def shutdown(self, wait=True, cancel_futures=False):
        self.shutdown_args = (wait, cancel_futures)


def test_hung_exact_check_falls_back_to_numeric_and_discards_pool(monkeypatch):
    hung = _HungPool()
    monkeypatch.setattr(equivalence, "_get_pool", lambda: hung)

    result = grade("18x+6", "6*(3*x+1)", timeout_s=0.01)

    assert result.status == "pass"
    assert result.method == "sympy_numeric"
    assert hung.shutdown_args == (False, True)


def test_grade_works_after_a_timeout(monkeypatch):
    monkeypatch.setattr(equivalence, "_get_pool", lambda: _HungPool())
    grade("18x+6", "6*(3*x+1)", timeout_s=0.01)
    monkeypatch.undo()

    result = grade("18x+7", "6*(3*x+1)")

    assert result.status == "fail"
    assert result.method == "sympy_exact"
