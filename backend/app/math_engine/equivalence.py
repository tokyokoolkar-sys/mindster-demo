from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Literal

import sympy

from app.math_engine.normalizer import allowed_names, parse_answer

NUMERIC_POINTS = (-2.3, -1.1, -0.4, 0.3, 0.7, 1.4, 2.2, 3.1)
MIN_VALID_POINTS = 5
REL_TOLERANCE = 1e-7
WORKER_START_TIMEOUT_S = 30.0

# Created lazily. A simplify that overruns the timeout is stuck in its worker,
# so the pool is discarded and recreated on the next call.
_pool: ProcessPoolExecutor | None = None


@dataclass(frozen=True)
class Grade:
    status: Literal["pass", "fail", "unclear"]
    method: Literal["sympy_exact", "sympy_numeric", "manual_review"]
    normalized: str | None  # str(parsed student expr), None if unparseable
    reason: str | None


def grade(
    raw: str,
    reference: str,
    variables: tuple[str, ...] = ("x",),
    timeout_s: float = 1.5,
) -> Grade:
    parsed = parse_answer(raw, variables)
    if parsed.expr is None:
        return Grade("unclear", "manual_review", None, parsed.reason)

    ref = _parse_reference(reference, variables)
    student = parsed.expr
    normalized = str(student)

    exact = _exact_is_zero(student - ref, timeout_s)
    if exact is True:
        return Grade("pass", "sympy_exact", normalized, None)

    if len(variables) > 1:
        return Grade("unclear", "manual_review", normalized, "multivariate")

    return _numeric_grade(student, ref, variables, normalized, exact_completed=exact is False)


def _parse_reference(reference: str, variables: tuple[str, ...]) -> sympy.Expr:
    # The reference is written by a reviewer and trusted, so a failure is a bug in the reference.
    try:
        # The bundled stub for sympify has no `locals` parameter; the runtime accepts it.
        ref = sympy.sympify(reference, locals=allowed_names(variables))  # pyright: ignore[reportCallIssue]
    except Exception as exc:
        raise ValueError(f"reference {reference!r} does not parse: {exc}") from exc
    if not isinstance(ref, sympy.Expr):
        raise ValueError(f"reference {reference!r} is not an expression")
    return ref


def _simplify_is_zero(diff_srepr: str) -> bool:
    # Runs in a worker process. It takes a string, not an Expr, so no live SymPy state is pickled.
    return sympy.simplify(sympy.sympify(diff_srepr)) == 0


def _get_pool() -> ProcessPoolExecutor:
    global _pool
    if _pool is None:
        pool = ProcessPoolExecutor(max_workers=1)
        # Starting a worker imports sympy, which takes about 1.4 s on Windows, close to
        # the default timeout. Wait for that here, so timeout_s covers only the simplify.
        try:
            pool.submit(_simplify_is_zero, "Integer(0)").result(timeout=WORKER_START_TIMEOUT_S)
        except Exception:
            _discard_pool(pool)
            raise
        _pool = pool
    return _pool


def _discard_pool(pool: ProcessPoolExecutor) -> None:
    global _pool
    if _pool is pool:
        _pool = None
    # Snapshot the workers first: shutdown() clears the private _processes map.
    # wait=False, because waiting would block on a hung simplify.
    workers = list((pool._processes or {}).values())
    pool.shutdown(wait=False, cancel_futures=True)
    for worker in workers:
        worker.terminate()


def _exact_is_zero(diff: sympy.Expr, timeout_s: float) -> bool | None:
    # True or False when simplify finished; None when it timed out or the worker failed.
    try:
        pool = _get_pool()
    except Exception:
        return None
    try:
        future = pool.submit(_simplify_is_zero, sympy.srepr(diff))
        return future.result(timeout=timeout_s)
    except Exception:
        # Timeout, or a broken worker. A simplify error would also land here; the
        # pool is rebuilt either way, which is the safe choice.
        _discard_pool(pool)
        return None


def _numeric_grade(
    student: sympy.Expr,
    ref: sympy.Expr,
    variables: tuple[str, ...],
    normalized: str,
    exact_completed: bool,
) -> Grade:
    pairs = []
    for point in NUMERIC_POINTS:
        student_value = _real_value(student, variables, point)
        ref_value = _real_value(ref, variables, point)
        if student_value is not None and ref_value is not None:
            pairs.append((student_value, ref_value))

    if len(pairs) < MIN_VALID_POINTS:
        return Grade("unclear", "manual_review", normalized, "too few valid points")

    if all(abs(s - r) <= REL_TOLERANCE * max(1, abs(r)) for s, r in pairs):
        return Grade("pass", "sympy_numeric", normalized, None)

    method = "sympy_exact" if exact_completed else "sympy_numeric"
    return Grade("fail", method, normalized, None)


def _real_value(expr: sympy.Expr, variables: tuple[str, ...], point: float) -> float | None:
    substitutions = [(sympy.Symbol(name, real=True), point) for name in variables]
    try:
        value = expr.subs(substitutions).evalf()
    except Exception:
        return None
    if not value.is_number or value.is_real is not True or value.is_finite is not True:
        return None
    return float(value)
