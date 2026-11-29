"""Seed content for the Calculus I study app.

Pure data and validation helpers. Nothing here touches the database.

Page numbers are 1-based: PAGES[i] is page i + 1, and every page number in this
file (concept pages, edge evidence, item evidence, CONFLICT_PAGES keys) uses that
numbering.
"""

from dataclasses import dataclass
from types import MappingProxyType

import networkx as nx

from app.math_engine.equivalence import grade
from app.trace.state_machine import Rule


@dataclass(frozen=True)
class Concept:
    slug: str
    name: str
    summary: str
    page: int


@dataclass(frozen=True)
class Edge:
    from_slug: str  # prerequisite
    to_slug: str  # dependent
    evidence_page: int
    confidence: float


@dataclass(frozen=True)
class DiagnosticItem:
    id: str
    concept_slug: str
    prompt_text: str
    reference_expr: str  # SymPy syntax
    variables: tuple[str, ...]
    misconception_rules: tuple[Rule, ...]
    evidence_page: int


@dataclass(frozen=True)
class Problem:
    id: str
    target_slug: str
    prompt_text: str
    reference_expr: str
    variables: tuple[str, ...]
    misconception_rules: tuple[Rule, ...]
    is_practice: bool


@dataclass(frozen=True)
class GapCase:
    id: str
    problem_id: str
    path: tuple[str, ...]  # prerequisites first, target last
    answers: tuple[str, ...]  # one per submission, up to the stop point
    expected_gap_slug: str


@dataclass(frozen=True)
class FalseDiagnosisCase:
    id: str
    kind: str  # "no_gap" | "careless_slip" | "unclear"
    problem_id: str
    root_answer: str
    path: tuple[str, ...]  # empty unless kind is "careless_slip"
    prerequisite_answers: tuple[str, ...]
    expected_outcome: str  # "no_gap" | "careless_slip" | "unclear"


PAGES: tuple[str, ...] = (
    """
Algebraic manipulation

Most calculus mistakes are algebra mistakes in disguise. Before you differentiate, you should be able to expand products, factor common terms, combine fractions, and move terms across an equals sign without changing the solution set.

Example: (x + 2)(x - 3) = x^2 - x - 6. Check it by substituting x = 0: the left side is -6 and the right side is -6.

When you simplify, keep the expression in one form for the whole step. Write 2(3x + 1) only once you have decided that the factor 2 belongs outside. A clean expression makes the next rule easy to apply.
""",
    """
Exponent rules

For a positive base a and whole numbers m and n, the exponent rules are:
x^m * x^n = x^(m+n)
(x^m)^n = x^(m*n)
x^0 = 1 for x not zero
x^(-n) = 1 / x^n

Example: x^2 * x^3 = x^5. Adding exponents works only when the bases match.

A fractional exponent is a root: x^(1/2) = sqrt(x). We use these rules constantly in the power rule on page 8, so practice them until you can apply them without stopping to think.
""",
    """
Linear functions

A linear function has the form f(x) = ax + b, where a is the slope and b is the y-intercept. Its graph is a straight line. The slope measures the change in output for each unit of change in input: slope = (change in y) / (change in x).

Example: f(x) = 3x + 1 has slope 3 and intercept 1. Every time x increases by 1, f(x) increases by 3.

Because the slope never changes, the rate of change of a linear function is constant. This fact is the starting point for the derivative of a line, which we reach on page 8.
""",
    """
Functions

A function assigns to each input x exactly one output. The set of allowed inputs is the domain, and the set of outputs is the range. The vertical line test on a graph tells you whether a curve is the graph of a function.

Example: f(x) = x^2 has domain all real numbers and range y >= 0. The equation x^2 + y^2 = 1 is not a function of x alone, because x = 0 gives two outputs, y = 1 and y = -1.

When a problem asks for a derivative, you need the function first. Write down its domain before you start, because a derivative is only meaningful where the function is defined.
""",
    """
Function notation

The symbol f(a) means the output of f when the input is a. To evaluate it, replace every x in the rule with the input.

Example: if f(x) = 2x + 1, then f(3) = 2(3) + 1 = 7. The notation f(x + h) means replace x with the quantity x + h, so f(x + h) = 2(x + h) + 1.

Do not confuse f(a) with f times a. The first is an output of the rule. The second is a product. Function notation also carries the derivative definition on page 8 and the composition idea on page 11.
""",
    """
Inverse functions

A function f has an inverse g when g(f(x)) = x for every x in the domain of f. The inverse reverses the work of the original rule. To find an inverse algebraically, write y = f(x), swap x and y, and solve for y.

Example: f(x) = 2x + 1 has inverse g(x) = (x - 1)/2. Check: g(f(x)) = (2x + 1 - 1)/2 = x.

A function has an inverse only when it is one-to-one, which means different inputs give different outputs. The natural logarithm on page 13 is the inverse of the exponential function, and its derivative rule depends on this idea.
""",
    """
Limits

The limit of f(x) as x approaches a is the value that f(x) gets close to as x gets close to a, without requiring x to equal a. We write lim_(x->a) f(x) = L.

Limit laws

If the limits of f and g exist, the limit of a sum is the sum of the limits, the limit of a product is the product of the limits, and the limit of a constant times f is the constant times the limit. Use these laws to split a complicated limit into simple pieces.

Example: lim_(x->2) (x^2 + 3) = 4 + 3 = 7.

Continuity

A function is continuous at a when lim_(x->a) f(x) = f(a). Polynomials are continuous everywhere. A jump or a hole breaks continuity. Continuity on a closed interval is needed for the extreme value theorem on page 17.
""",
    """
Derivative definition

The derivative of f at x is f'(x) = lim_(h->0) [f(x + h) - f(x)] / h, when this limit exists. It is the slope of the tangent line, or the instantaneous rate of change.

Power rule for derivatives

For any real number n, d/dx [x^n] = n * x^(n-1).
Example: d/dx [x^3] = 3 * x^2. Example: d/dx [x^(1/2)] = (1/2) * x^(-1/2).

The power rule is the fastest route to the derivative of a polynomial.
The derivative of a linear function u = ax + b is du/dx = a.
Use this fact whenever the inner function is linear.

Check: the derivative of 3x + 1 is 3, because the constant term has zero rate of change.
""",
    """
Constant multiple and sum rules

If c is a constant, d/dx [c f(x)] = c f'(x). The derivative of a sum is the sum of the derivatives: d/dx [f(x) + g(x)] = f'(x) + g'(x). Subtraction works the same way.

Example: d/dx [4x^3 - 2x] = 12x^2 - 2.

Product rule

For products the derivative is not the product of the derivatives. The product rule says d/dx [f(x) g(x)] = f'(x) g(x) + f(x) g'(x).

Example: d/dx [x (x^2 + 1)] = 1 * (x^2 + 1) + x * 2x = 3x^2 + 1.

Check the answer by expanding first: x(x^2 + 1) = x^3 + x, whose derivative is 3x^2 + 1. The two methods must agree.
""",
    """
Quotient rule

For a quotient, d/dx [f(x) / g(x)] = (f'(x) g(x) - f(x) g'(x)) / g(x)^2, where g(x) is not zero. It can be derived from the product rule by writing f/g = f * g^(-1).

Example: d/dx [x / (x + 1)] = ((1)(x + 1) - x(1)) / (x + 1)^2 = 1 / (x + 1)^2.

Trig derivatives

The derivatives of the basic trig functions come from the limit definition and two standard limits.
d/dx sin(x) = cos(x).
d/dx cos(x) = -sin(x).
d/dx tan(x) = sec(x)^2.

These are short facts to memorize, because later problems combine them with the chain rule on page 14. Check the sign on the cosine derivative every time; it is the most common slip.
""",
    """
Composite functions

A composite function is a function built from another. If f(u) is the outer function and g(x) is the inner function, then f(g(x)) is the composite. Read it from the inside out: first apply g, then apply f.

In y = (3x + 1)^2 the inner function is u = 3x + 1 and the outer function is u^2. So y = f(g(x)) with f(u) = u^2 and g(x) = 3x + 1.

Identifying the inner function is the first step of the chain rule. A common error is to choose the whole expression as the inner function. The inner function is the part that sits inside the outer operation, here 3x + 1.

Write the composition out as a check: f(g(x)) = (3x + 1)^2 matches the original expression.
""",
    """
Exponential derivatives

The exponential function e^x is special because it is its own derivative: d/dx [e^x] = e^x. For a general base a > 0, d/dx [a^x] = a^x * ln(a).

Example: d/dx [e^(2x)] needs the chain rule, which we develop on page 14. For now, note that the derivative of e^x equals the height of the curve at every point.

The exponent rules from page 2 remain useful. Write a^x as e^(x ln a) when you want a single base. Exponential derivatives appear in population growth and in continuously compounded interest, where the rate of change is proportional to the amount present.
""",
    """
Logarithm derivatives

In these notes, log(x) and ln(x) both mean the natural logarithm, the base-e logarithm. It is the logarithm that is inverse to e^x, as on page 6.

d/dx [ln(x)] = 1 / x for x > 0.

Example: d/dx [ln(x^2 + 1)] needs the chain rule on page 14, and gives 2x / (x^2 + 1).

Logarithms turn products into sums and quotients into differences: ln(ab) = ln(a) + ln(b), and ln(a/b) = ln(a) - ln(b). These rules often simplify a messy product before you differentiate. Logarithmic differentiation uses them to handle variable exponents such as x^x.
""",
    """
Chain rule

The chain rule differentiates a composite function. The rule is:
d/dx [f(g(x))] = f'(g(x)) * g'(x)

In words: differentiate the outer function, leave the inner function unchanged, then multiply by the derivative of the inner function.

Worked example. Differentiate y = (3x + 1)^2.
Outer function: f(u) = u^2, so f'(u) = 2u.
Inner function: g(x) = 3x + 1, so g'(x) = 3.
Then dy/dx = f'(g(x)) * g'(x) = 2(3x + 1) * 3 = 6(3x + 1).

The factor 3 comes from the inner derivative g'(x) = 3. Forgetting it gives 2(3x + 1), which is wrong by a factor of 3.

For the inner derivative, use the result from page 8: the derivative of 3x + 1 is 3.
""",
    """
Implicit differentiation

Some equations define y as a function of x without solving for y. Differentiate both sides with respect to x. Every time you differentiate a term that contains y, multiply by dy/dx, because y depends on x through the chain rule on page 14.

Example: for x^2 + y^2 = 25, differentiate: 2x + 2y dy/dx = 0. So dy/dx = -x / y.

Check at the point (3, 4): dy/dx = -3/4. The circle is falling to the right at that point, which matches the picture.

Implicit differentiation is the method behind related rates on page 16.
""",
    """
Related rates

In a related rates problem, two quantities change in time and are linked by an equation. Differentiate that equation with respect to time t, using implicit differentiation from page 15, then substitute the known values.

Example: a square's side s grows at 2 cm/s. Its area A = s^2, so dA/dt = 2s ds/dt. When s = 5, dA/dt = 20 cm^2/s.

Linear approximation

Near a point a, a smooth function is close to its tangent line: L(x) = f(a) + f'(a)(x - a). This is the linear approximation of f, and it is accurate when x is near a.

Example: near x = 0, the approximation of sqrt(1 + x) is 1 + x/2. Use it to estimate values quickly, and check the size of the error when you need more accuracy.
""",
    """
Extrema

An absolute maximum or minimum of f on an interval is its largest or smallest output. A local extremum holds only near a point. On a closed interval, the extreme value theorem guarantees absolute extrema when f is continuous, as noted on page 7.

Critical numbers are points where f'(x) = 0 or f' does not exist. Test them, along with the endpoints, to find the absolute extrema. Example: f(x) = x^2 on [-1, 2] has absolute minimum 0 at x = 0 and absolute maximum 4 at x = 2.

Mean value theorem

If f is continuous on [a, b] and differentiable on (a, b), there is some c in (a, b) with f'(c) = (f(b) - f(a)) / (b - a). The slope of the secant line equals the slope of some tangent line.

Example: f(x) = x^2 on [0, 2] gives c = 1.
""",
    """
Curve sketching

To sketch a curve, list its key features: intercepts, domain, asymptotes, intervals where f is increasing or decreasing, and concavity. Use the first derivative for increasing and decreasing behavior, and the second derivative for concavity.

Example: f(x) = x^3 - 3x. Then f'(x) = 3x^2 - 3 = 3(x - 1)(x + 1). The critical numbers are x = -1 and x = 1. f is increasing before x = -1, decreasing between -1 and 1, and increasing after x = 1.

The extrema from page 17 appear as turning points: a local maximum at x = -1 with value 2, and a local minimum at x = 1 with value -2.

For a rational function, use the quotient rule from page 10 when you need the critical points.
""",
    """
Source B: Leibniz notation

This source uses Leibniz notation throughout. For a composite y = f(u) with u = g(x), the chain rule is written
dy/dx = dy/du * du/dx.

The same worked example reads: y = u^2 with u = 3x + 1. Then dy/du = 2u and du/dx = 3, so dy/dx = 2u * 3 = 6(3x + 1).

The two notations describe the same rule. Prime notation writes f'(g(x)) * g'(x), while Leibniz writes dy/dx = dy/du * du/dx. Read the notation carefully before comparing results across sources.
""",
    """
Source B: common logarithms

This source writes log(x) for the base-10 logarithm, so log(10) = 1. The logarithm in this source is not the natural logarithm used on page 13.

The derivative rule in this source is d/dx [log(x)] = 1 / (x ln(10)), where ln is the natural logarithm.

When a student reads log in a Source B problem, check the base first. Converting between bases uses log(x) = ln(x) / ln(10). The rules for exponents and products are the same in every base.
""",
)

# Source B pages that state a rule in a different convention from the main notes.
CONFLICT_PAGES = MappingProxyType(
    {
        19: "Chain rule in Leibniz notation (dy/dx = dy/du * du/dx) instead of the prime notation used on page 14.",
        20: "log(x) means the base-10 logarithm here, while page 13 uses log(x) and ln(x) for the natural logarithm.",
    }
)

CONCEPTS: tuple[Concept, ...] = (
    Concept("algebraic-manipulation", "Algebraic manipulation", "Expanding, factoring and simplifying expressions before calculus.", 1),
    Concept("exponent-rules", "Exponent rules", "Multiplying, dividing and raising powers.", 2),
    Concept("linear-functions", "Linear functions", "Lines of the form ax + b and their constant slope.", 3),
    Concept("functions", "Functions", "Inputs, outputs, domain and range.", 4),
    Concept("function-notation", "Function notation", "Evaluating f(a) and f(x + h).", 5),
    Concept("composite-functions", "Composite functions", "Building f(g(x)) and identifying inner and outer functions.", 11),
    Concept("inverse-functions", "Inverse functions", "Undoing a function, and the one-to-one condition.", 6),
    Concept("limits", "Limits", "The value a function approaches as x approaches a point.", 7),
    Concept("limit-laws", "Limit laws", "Rules for limits of sums, products and constant multiples.", 7),
    Concept("continuity", "Continuity", "Functions with no jumps or holes at a point.", 7),
    Concept("derivative-definition", "Derivative definition", "The derivative as a limit of difference quotients.", 8),
    Concept("power-rule-derivatives", "Power rule for derivatives", "Differentiating x^n and linear functions.", 8),
    Concept("constant-multiple-and-sum-rules", "Constant multiple and sum rules", "Differentiating scaled terms and sums.", 9),
    Concept("product-rule", "Product rule", "Differentiating a product of two functions.", 9),
    Concept("quotient-rule", "Quotient rule", "Differentiating a ratio of two functions.", 10),
    Concept("chain-rule", "Chain rule", "Differentiating a composite as outer derivative times inner derivative.", 14),
    Concept("trig-derivatives", "Trig derivatives", "Derivatives of sine, cosine and tangent.", 10),
    Concept("exponential-derivatives", "Exponential derivatives", "Derivatives of e^x and a^x.", 12),
    Concept("logarithm-derivatives", "Logarithm derivatives", "Derivative of the natural logarithm and log rules.", 13),
    Concept("implicit-differentiation", "Implicit differentiation", "Differentiating equations that define y implicitly.", 15),
    Concept("related-rates", "Related rates", "Differentiating a relation between quantities that change in time.", 16),
    Concept("linear-approximation", "Linear approximation", "Estimating a function near a point with its tangent line.", 16),
    Concept("extrema", "Extrema", "Absolute and local maxima and minima.", 17),
    Concept("mean-value-theorem", "Mean value theorem", "A secant slope equals some tangent slope.", 17),
    Concept("curve-sketching", "Curve sketching", "Using derivatives to describe the shape of a graph.", 18),
)

EDGES: tuple[Edge, ...] = (
    Edge("algebraic-manipulation", "exponent-rules", 2, 0.9),
    Edge("algebraic-manipulation", "linear-functions", 3, 0.7),
    Edge("functions", "linear-functions", 3, 0.8),
    Edge("functions", "function-notation", 5, 0.9),
    Edge("functions", "inverse-functions", 6, 0.8),
    Edge("function-notation", "composite-functions", 11, 0.9),
    Edge("function-notation", "derivative-definition", 8, 0.7),
    Edge("inverse-functions", "logarithm-derivatives", 13, 0.8),
    Edge("limits", "limit-laws", 7, 0.9),
    Edge("limits", "continuity", 7, 0.8),
    Edge("limit-laws", "continuity", 7, 0.6),
    Edge("limits", "derivative-definition", 8, 0.9),
    Edge("derivative-definition", "power-rule-derivatives", 8, 0.9),
    Edge("exponent-rules", "power-rule-derivatives", 8, 0.8),
    Edge("power-rule-derivatives", "constant-multiple-and-sum-rules", 9, 0.9),
    Edge("power-rule-derivatives", "product-rule", 9, 0.8),
    Edge("product-rule", "quotient-rule", 10, 0.8),
    Edge("power-rule-derivatives", "quotient-rule", 10, 0.7),
    Edge("limits", "trig-derivatives", 10, 0.7),
    Edge("derivative-definition", "trig-derivatives", 10, 0.8),
    Edge("composite-functions", "chain-rule", 14, 0.95),
    Edge("power-rule-derivatives", "chain-rule", 14, 0.95),
    Edge("exponent-rules", "exponential-derivatives", 12, 0.8),
    Edge("derivative-definition", "exponential-derivatives", 12, 0.7),
    Edge("exponential-derivatives", "logarithm-derivatives", 13, 0.9),
    Edge("chain-rule", "implicit-differentiation", 15, 0.9),
    Edge("implicit-differentiation", "related-rates", 16, 0.9),
    Edge("linear-functions", "linear-approximation", 16, 0.8),
    Edge("derivative-definition", "linear-approximation", 16, 0.8),
    Edge("continuity", "extrema", 17, 0.8),
    Edge("power-rule-derivatives", "extrema", 17, 0.7),
    Edge("continuity", "mean-value-theorem", 17, 0.9),
    Edge("extrema", "mean-value-theorem", 17, 0.8),
    Edge("extrema", "curve-sketching", 18, 0.9),
    Edge("quotient-rule", "curve-sketching", 18, 0.7),
)

# One diagnostic item per concept that appears on a gap or false-diagnosis path.
# The three fixture items (composite-functions, power-rule-derivatives, chain-rule)
# are exact; their text is checked by validate().
DIAGNOSTIC_ITEMS: tuple[DiagnosticItem, ...] = (
    DiagnosticItem(
        id="composite-functions-1",
        concept_slug="composite-functions",
        prompt_text="Identify the inner function u = g(x) in y = (3x + 1)^2.",
        reference_expr="3*x+1",
        variables=("x",),
        misconception_rules=(),
        evidence_page=11,
    ),
    DiagnosticItem(
        id="power-rule-derivatives-1",
        concept_slug="power-rule-derivatives",
        prompt_text="What is du/dx for u = 3x + 1?",
        reference_expr="3",
        variables=("x",),
        misconception_rules=(),
        evidence_page=8,
    ),
    DiagnosticItem(
        id="chain-rule-1",
        concept_slug="chain-rule",
        prompt_text="Differentiate y = (3x + 1)^2.",
        reference_expr="6*(3*x+1)",
        variables=("x",),
        misconception_rules=(
            Rule("concept", "2*(3*x+1)"),
            Rule("slip", "6*(3*x-1)"),
            Rule("slip", "6*(3*x+1)+1"),
        ),
        evidence_page=14,
    ),
    DiagnosticItem(
        id="derivative-definition-1",
        concept_slug="derivative-definition",
        prompt_text="Using the limit definition, find f'(x) for f(x) = x^2.",
        reference_expr="2*x",
        variables=("x",),
        misconception_rules=(Rule("concept", "x**2"),),
        evidence_page=8,
    ),
    DiagnosticItem(
        id="exponent-rules-1",
        concept_slug="exponent-rules",
        prompt_text="Simplify x^2 * x^3.",
        reference_expr="x**5",
        variables=("x",),
        misconception_rules=(Rule("concept", "x**6"),),
        evidence_page=2,
    ),
    DiagnosticItem(
        id="function-notation-1",
        concept_slug="function-notation",
        prompt_text="If f(x) = 2x + 1, what is f(3)?",
        reference_expr="7",
        variables=("x",),
        misconception_rules=(Rule("concept", "3*(2*x+1)"),),
        evidence_page=5,
    ),
)

PROBLEMS: tuple[Problem, ...] = (
    Problem(
        id="chain-rule-root",
        target_slug="chain-rule",
        prompt_text="Differentiate y = (3x + 1)^2.",
        reference_expr="6*(3*x+1)",
        variables=("x",),
        misconception_rules=(
            Rule("concept", "2*(3*x+1)"),
            Rule("slip", "6*(3*x-1)"),
            Rule("slip", "6*(3*x+1)+1"),
        ),
        is_practice=False,
    ),
    Problem(
        id="chain-rule-practice",
        target_slug="chain-rule",
        prompt_text="Differentiate y = (2x - 1)^3.",
        reference_expr="6*(2*x-1)**2",
        variables=("x",),
        misconception_rules=(
            Rule("concept", "3*(2*x-1)**2"),
            Rule("slip", "6*(2*x+1)**2"),
        ),
        is_practice=True,
    ),
)

GAP_CASES: tuple[GapCase, ...] = (
    GapCase("gap-01", "chain-rule-root", ("composite-functions", "chain-rule"), ("(3x+1)^2",), "composite-functions"),
    GapCase("gap-02", "chain-rule-root", ("power-rule-derivatives", "chain-rule"), ("3x",), "power-rule-derivatives"),
    GapCase(
        "gap-03",
        "chain-rule-root",
        ("derivative-definition", "power-rule-derivatives", "chain-rule"),
        ("x^2",),
        "derivative-definition",
    ),
    GapCase(
        "gap-04",
        "chain-rule-root",
        ("exponent-rules", "power-rule-derivatives", "chain-rule"),
        ("x^6",),
        "exponent-rules",
    ),
    GapCase(
        "gap-05",
        "chain-rule-root",
        ("function-notation", "composite-functions", "chain-rule"),
        ("5",),
        "function-notation",
    ),
    GapCase("gap-06", "chain-rule-root", ("composite-functions", "chain-rule"), ("3",), "composite-functions"),
    GapCase("gap-07", "chain-rule-root", ("composite-functions", "chain-rule"), ("3x+1", "2(3x+1)"), "chain-rule"),
    GapCase("gap-08", "chain-rule-root", ("power-rule-derivatives", "chain-rule"), ("3", "2(3x+1)"), "chain-rule"),
    GapCase(
        "gap-09",
        "chain-rule-root",
        ("exponent-rules", "power-rule-derivatives", "chain-rule"),
        ("x^5", "2"),
        "power-rule-derivatives",
    ),
    GapCase(
        "gap-10",
        "chain-rule-root",
        ("derivative-definition", "power-rule-derivatives", "chain-rule"),
        ("2*x", "2"),
        "power-rule-derivatives",
    ),
)

FALSE_DIAGNOSIS_CASES: tuple[FalseDiagnosisCase, ...] = (
    FalseDiagnosisCase("false-01", "no_gap", "chain-rule-root", "6*(3*x+1)", (), (), "no_gap"),
    FalseDiagnosisCase("false-02", "no_gap", "chain-rule-root", "18*x+6", (), (), "no_gap"),
    FalseDiagnosisCase("false-03", "no_gap", "chain-rule-root", "(3*x+1)*6", (), (), "no_gap"),
    FalseDiagnosisCase("false-04", "no_gap", "chain-rule-root", "6 + 18x", (), (), "no_gap"),
    FalseDiagnosisCase(
        "false-05",
        "careless_slip",
        "chain-rule-root",
        "6(3x-1)",
        ("composite-functions", "chain-rule"),
        ("3x+1",),
        "careless_slip",
    ),
    FalseDiagnosisCase(
        "false-06",
        "careless_slip",
        "chain-rule-root",
        "6*(3*x+1)+1",
        ("power-rule-derivatives", "chain-rule"),
        ("3",),
        "careless_slip",
    ),
    FalseDiagnosisCase(
        "false-07",
        "careless_slip",
        "chain-rule-root",
        "6(3x-1)",
        ("exponent-rules", "power-rule-derivatives", "chain-rule"),
        ("x^5", "3"),
        "careless_slip",
    ),
    FalseDiagnosisCase("false-08", "unclear", "chain-rule-root", "6(3y+1)", (), (), "unclear"),
    FalseDiagnosisCase("false-09", "unclear", "chain-rule-root", "dy/dx", (), (), "unclear"),
    FalseDiagnosisCase("false-10", "unclear", "chain-rule-root", "?", (), (), "unclear"),
)

_FIXTURE_ITEMS: dict[str, tuple[str, str, tuple[tuple[str, str], ...]]] = {
    "composite-functions": ("Identify the inner function u = g(x) in y = (3x + 1)^2.", "3*x+1", ()),
    "power-rule-derivatives": ("What is du/dx for u = 3x + 1?", "3", ()),
    "chain-rule": (
        "Differentiate y = (3x + 1)^2.",
        "6*(3*x+1)",
        (("concept", "2*(3*x+1)"), ("slip", "6*(3*x-1)"), ("slip", "6*(3*x+1)+1")),
    ),
}

_SLUGS = frozenset(concept.slug for concept in CONCEPTS)


def _graph() -> nx.DiGraph:
    graph = nx.DiGraph()
    graph.add_nodes_from(_SLUGS)
    graph.add_edges_from((edge.from_slug, edge.to_slug) for edge in EDGES)
    return graph


def _path_problems(label: str, path: tuple[str, ...], target: str, graph: nx.DiGraph) -> list[str]:
    if not 2 <= len(path) <= 3:
        return [f"{label}: path must have 2 to 3 concepts, has {len(path)}"]
    unknown = [slug for slug in path if slug not in _SLUGS]
    if unknown:
        return [f"{label}: unknown concept {unknown[0]}"]
    problems: list[str] = []
    if path[-1] != target:
        problems.append(f"{label}: path must end at {target}, ends at {path[-1]}")
    for before, after in zip(path, path[1:]):
        if not nx.has_path(graph, before, after):
            problems.append(f"{label}: no edge path {before} -> {after}")
    return problems


def _grade_status(raw: str, reference: str, variables: tuple[str, ...]) -> str:
    return grade(raw, reference, variables).status


def validate() -> list[str]:
    problems: list[str] = []
    graph = _graph()

    # Pages
    for number, text in enumerate(PAGES, start=1):
        words = len(text.split())
        if not 60 <= words <= 250:
            problems.append(f"page {number} has {words} words, need 60 to 250")
    if not 16 <= len(PAGES) <= 20:
        problems.append(f"PAGES has {len(PAGES)} entries, need 16 to 20")

    def page_text(number: int) -> str:
        return PAGES[number - 1]

    if "The derivative of a linear function u = ax + b is du/dx = a." not in page_text(8):
        problems.append("page 8 is missing the linear derivative sentence")
    if "In y = (3x + 1)^2 the inner function is u = 3x + 1 and the outer function is u^2." not in page_text(11):
        problems.append("page 11 is missing the composite example sentence")
    for required in ("d/dx [f(g(x))] = f'(g(x)) * g'(x)", "6(3x + 1)", "factor 3"):
        if required not in page_text(14):
            problems.append(f"page 14 is missing {required!r}")
    for number in CONFLICT_PAGES:
        if not 1 <= number <= len(PAGES):
            problems.append(f"CONFLICT_PAGES key {number} is outside PAGES")

    # Concepts
    slugs = [concept.slug for concept in CONCEPTS]
    if len(set(slugs)) != len(slugs):
        problems.append("concept slugs are not unique")
    if len(CONCEPTS) != 25:
        problems.append(f"expected 25 concepts, found {len(CONCEPTS)}")
    for concept in CONCEPTS:
        if not 1 <= concept.page <= len(PAGES):
            problems.append(f"concept {concept.slug} page {concept.page} is outside PAGES")
        elif concept.name.lower() not in page_text(concept.page).lower():
            problems.append(f"page {concept.page} does not discuss {concept.name}")

    # Edges
    if not 25 <= len(EDGES) <= 40:
        problems.append(f"expected 25 to 40 edges, found {len(EDGES)}")
    seen_pairs: set[tuple[str, str]] = set()
    for edge in EDGES:
        label = f"edge {edge.from_slug} -> {edge.to_slug}"
        if edge.from_slug not in _SLUGS or edge.to_slug not in _SLUGS:
            problems.append(f"{label}: unknown concept")
            continue
        if edge.from_slug == edge.to_slug:
            problems.append(f"{label}: self loop")
        if (edge.from_slug, edge.to_slug) in seen_pairs:
            problems.append(f"{label}: duplicate")
        seen_pairs.add((edge.from_slug, edge.to_slug))
        if not 1 <= edge.evidence_page <= len(PAGES):
            problems.append(f"{label}: evidence page {edge.evidence_page} is outside PAGES")
        if not 0.0 <= edge.confidence <= 1.0:
            problems.append(f"{label}: confidence {edge.confidence} is outside 0 to 1")
    if not nx.is_directed_acyclic_graph(graph):
        problems.append("the prerequisite graph has a cycle")
    for before, after in (("composite-functions", "chain-rule"), ("power-rule-derivatives", "chain-rule")):
        if (before, after) not in seen_pairs:
            problems.append(f"required edge {before} -> {after} is missing")

    # Diagnostic items
    item_ids = [item.id for item in DIAGNOSTIC_ITEMS]
    if len(set(item_ids)) != len(item_ids):
        problems.append("diagnostic item ids are not unique")
    concept_counts: dict[str, int] = {}
    for item in DIAGNOSTIC_ITEMS:
        concept_counts[item.concept_slug] = concept_counts.get(item.concept_slug, 0) + 1
        label = f"item {item.id}"
        if item.concept_slug not in _SLUGS:
            problems.append(f"{label}: unknown concept {item.concept_slug}")
            continue
        if not 1 <= item.evidence_page <= len(PAGES):
            problems.append(f"{label}: evidence page {item.evidence_page} is outside PAGES")
        if _grade_status(item.reference_expr, item.reference_expr, item.variables) != "pass":
            problems.append(f"{label}: reference {item.reference_expr!r} does not parse")
        for rule in item.misconception_rules:
            if rule.kind not in ("concept", "slip"):
                problems.append(f"{label}: rule kind {rule.kind!r} is not concept or slip")
            if _grade_status(rule.sympy_expr, item.reference_expr, item.variables) != "fail":
                problems.append(f"{label}: rule {rule.sympy_expr!r} is equivalent to the reference")
    if any(count > 1 for count in concept_counts.values()):
        problems.append("a concept has more than one diagnostic item")
    for slug, (prompt, reference, rules) in _FIXTURE_ITEMS.items():
        matches = [item for item in DIAGNOSTIC_ITEMS if item.concept_slug == slug]
        if len(matches) != 1:
            problems.append(f"fixture concept {slug} needs exactly one item")
            continue
        item = matches[0]
        actual_rules = tuple((rule.kind, rule.sympy_expr) for rule in item.misconception_rules)
        if (item.prompt_text, item.reference_expr, actual_rules) != (prompt, reference, rules):
            problems.append(f"fixture item for {slug} does not match the specified text")

    # Problems
    problem_ids = [problem.id for problem in PROBLEMS]
    if len(set(problem_ids)) != len(problem_ids):
        problems.append("problem ids are not unique")
    problems_by_id = {problem.id: problem for problem in PROBLEMS}
    root = problems_by_id.get("chain-rule-root")
    if root is None or root.prompt_text != "Differentiate y = (3x + 1)^2." or root.reference_expr != "6*(3*x+1)" or root.is_practice:
        problems.append("root fixture problem is missing or does not match the specification")
    practice = problems_by_id.get("chain-rule-practice")
    if practice is None or practice.prompt_text != "Differentiate y = (2x - 1)^3." or practice.reference_expr != "6*(2*x-1)**2" or not practice.is_practice:
        problems.append("practice problem is missing or does not match the specification")
    for problem in PROBLEMS:
        label = f"problem {problem.id}"
        if problem.target_slug not in _SLUGS:
            problems.append(f"{label}: unknown target {problem.target_slug}")
        if _grade_status(problem.reference_expr, problem.reference_expr, problem.variables) != "pass":
            problems.append(f"{label}: reference does not parse")
        for rule in problem.misconception_rules:
            if _grade_status(rule.sympy_expr, problem.reference_expr, problem.variables) != "fail":
                problems.append(f"{label}: rule {rule.sympy_expr!r} is equivalent to the reference")

    # Gap cases
    if len(GAP_CASES) != 10:
        problems.append(f"expected 10 gap cases, found {len(GAP_CASES)}")
    if len({case.id for case in GAP_CASES}) != len(GAP_CASES):
        problems.append("gap case ids are not unique")
    for case in GAP_CASES:
        label = f"gap case {case.id}"
        if case.problem_id not in problems_by_id:
            problems.append(f"{label}: unknown problem {case.problem_id}")
            continue
        target = problems_by_id[case.problem_id].target_slug
        problems += _path_problems(label, case.path, target, graph)
        if case.expected_gap_slug not in case.path:
            problems.append(f"{label}: expected gap {case.expected_gap_slug} is not on the path")
        if not 1 <= len(case.answers) <= len(case.path):
            problems.append(f"{label}: needs 1 to {len(case.path)} answers, has {len(case.answers)}")

    # False-diagnosis cases
    if len(FALSE_DIAGNOSIS_CASES) != 10:
        problems.append(f"expected 10 false-diagnosis cases, found {len(FALSE_DIAGNOSIS_CASES)}")
    kinds = [case.kind for case in FALSE_DIAGNOSIS_CASES]
    expected_kinds = {"no_gap": 4, "careless_slip": 3, "unclear": 3}
    for kind, count in expected_kinds.items():
        if kinds.count(kind) != count:
            problems.append(f"expected {count} {kind} false-diagnosis cases, found {kinds.count(kind)}")
    for case in FALSE_DIAGNOSIS_CASES:
        label = f"false case {case.id}"
        if case.kind != case.expected_outcome:
            problems.append(f"{label}: kind and expected_outcome differ")
        if case.problem_id not in problems_by_id:
            problems.append(f"{label}: unknown problem {case.problem_id}")
            continue
        problem = problems_by_id[case.problem_id]
        status = _grade_status(case.root_answer, problem.reference_expr, problem.variables)
        if case.kind == "no_gap":
            if status != "pass" or case.path:
                problems.append(f"{label}: no_gap needs a passing root answer and no path")
        elif case.kind == "unclear":
            if status != "unclear" or case.path:
                problems.append(f"{label}: unclear needs an unclear root answer and no path")
        elif case.kind == "careless_slip":
            problems += _path_problems(label, case.path, problem.target_slug, graph)
            if len(case.prerequisite_answers) != len(case.path) - 1:
                problems.append(f"{label}: needs {len(case.path) - 1} prerequisite answers")
            for slug, answer in zip(case.path, case.prerequisite_answers):
                matches = [item for item in DIAGNOSTIC_ITEMS if item.concept_slug == slug]
                if matches and _grade_status(answer, matches[0].reference_expr, matches[0].variables) != "pass":
                    problems.append(f"{label}: prerequisite answer {answer!r} is not correct for {slug}")
            target_item = [item for item in DIAGNOSTIC_ITEMS if item.concept_slug == problem.target_slug]
            if status != "fail" or not target_item or not any(
                rule.kind == "slip" and _grade_status(case.root_answer, rule.sympy_expr, target_item[0].variables) == "pass"
                for rule in target_item[0].misconception_rules
            ):
                problems.append(f"{label}: root answer must fail and match a slip rule on the target")

    return problems
