import re
from dataclasses import dataclass
from typing import Any

import sympy
from sympy.parsing.latex import parse_latex
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

MAX_LENGTH = 200
MAX_LITERAL = 10**6
MAX_EXPONENT = 100
FORBIDDEN_TOKENS = ("__", "import", "lambda", ";", "eval", "exec")
# Longest alternatives first, so "dy/dx" is never read as "d/dx" or "y".
PREFIX_PATTERN = re.compile(r"dy/dx|d/dx|f'\(x\)|f\(x\)|y'|y", re.IGNORECASE)


@dataclass(frozen=True)
class Parsed:
    expr: sympy.Expr | None  # None when unparseable
    reason: str | None  # None on success, else a short reason


def allowed_names(variables: tuple[str, ...]) -> dict[str, Any]:
    # A fresh dict per call: parse_expr and eval may write into the dicts they receive.
    names: dict[str, Any] = {
        "sin": sympy.sin,
        "cos": sympy.cos,
        "tan": sympy.tan,
        "exp": sympy.exp,
        "log": sympy.log,
        "ln": sympy.log,
        "sqrt": sympy.sqrt,
        "pi": sympy.pi,
        "E": sympy.E,
        "e": sympy.E,
    }
    names.update({name: sympy.Symbol(name, real=True) for name in variables})
    return names


def parse_answer(raw: str, variables: tuple[str, ...] = ("x",)) -> Parsed:
    text = raw.strip()
    if len(text) > MAX_LENGTH:
        return Parsed(None, "too long")
    # parse_expr calls eval, so these must be rejected before any parsing.
    if any(token in text for token in FORBIDDEN_TOKENS):
        return Parsed(None, "forbidden token")

    text = _strip_prefix(text)
    if "=" in text:
        return Parsed(None, "equation")

    # Parse without evaluation first: evaluating 2^10^10 never finishes, so the size
    # check must see the unevaluated tree.
    is_latex = "\\" in text
    try:
        tree: Any = (
            parse_latex(text) if is_latex else _parse_plain(text, variables, evaluate=False)
        )
    except Exception:
        return Parsed(None, "latex syntax" if is_latex else "syntax")

    if not isinstance(tree, sympy.Expr):
        return Parsed(None, "syntax")
    if _too_large(tree):
        return Parsed(None, "too large")

    if is_latex:
        expr: Any = tree
    else:
        try:
            expr = _parse_plain(text, variables, evaluate=True)
        except Exception:
            return Parsed(None, "syntax")

    if not isinstance(expr, sympy.Expr):
        return Parsed(None, "syntax")

    expr = _canonicalize(expr, variables)
    unknown = sorted(
        s.name
        for s in expr.free_symbols
        if isinstance(s, sympy.Symbol) and s.name not in variables
    )
    if unknown:
        return Parsed(None, f"unknown symbol {unknown[0]}")
    return Parsed(expr, None)


def _parse_plain(text: str, variables: tuple[str, ...], evaluate: bool) -> Any:
    return parse_expr(
        _to_sympy_syntax(text),
        local_dict=allowed_names(variables),
        global_dict=_global_dict(variables),
        transformations=standard_transformations
        + (implicit_multiplication_application, convert_xor),
        evaluate=evaluate,
    )


def _too_large(tree: sympy.Basic) -> bool:
    for node in sympy.preorder_traversal(tree):
        if isinstance(node, sympy.Rational | sympy.Float) and abs(node) > MAX_LITERAL:
            return True
        if isinstance(node, sympy.Pow):
            exponent = node.exp
            if exponent.is_Number and abs(exponent) > MAX_EXPONENT:
                return True
            # A power inside an exponent is a tower such as 2^10^10.
            if any(isinstance(inner, sympy.Pow) for inner in sympy.preorder_traversal(exponent)):
                return True
    return False


def _strip_prefix(text: str) -> str:
    left, sep, right = text.partition("=")
    if sep and PREFIX_PATTERN.fullmatch(left.strip()):
        return right
    return text


def _to_sympy_syntax(text: str) -> str:
    return (
        text.replace("^", "**")
        .replace("·", "*")
        .replace("×", "*")
        .replace("−", "-")
    )


def _global_dict(variables: tuple[str, ...]) -> dict[str, Any]:
    # __builtins__ is emptied so that names the ALLOWED table does not hold cannot
    # reach Python builtins through eval.
    return {
        "Integer": sympy.Integer,
        "Float": sympy.Float,
        "Rational": sympy.Rational,
        "Symbol": sympy.Symbol,
        # evaluate=False rewrites operators into these class names.
        "Add": sympy.Add,
        "Mul": sympy.Mul,
        "Pow": sympy.Pow,
        "__builtins__": {},
        **allowed_names(variables),
    }


def _canonicalize(expr: sympy.Expr, variables: tuple[str, ...]) -> sympy.Expr:
    # Student and reference must share the same real=True Symbol objects so that
    # subtraction cancels; LaTeX output uses plain Symbols.
    replacements = {
        s: sympy.Symbol(s.name, real=True)
        for s in expr.free_symbols
        if isinstance(s, sympy.Symbol) and s.name in variables
    }
    result = expr.xreplace(replacements)
    return result if isinstance(result, sympy.Expr) else expr
