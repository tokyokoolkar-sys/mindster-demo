from dataclasses import dataclass
from typing import Literal, cast

from rapidfuzz import fuzz

from app.retrieval.hybrid_search import Evidence

MIN_QUOTE_CHARS = 20
MIN_SCORE = 82.0

Status = Literal["supported", "insufficient_evidence", "conflicting_sources"]
_STATUSES: tuple[str, ...] = ("supported", "insufficient_evidence", "conflicting_sources")

INSUFFICIENT_MESSAGE = (
    "The course material retrieved for this question does not clearly support an answer. "
    "Open the suggested page to check the source directly."
)

_CHAR_MAP = str.maketrans(
    {
        "‐": "-",  # hyphen
        "‑": "-",  # non-breaking hyphen
        "‒": "-",  # figure dash
        "–": "-",  # en dash
        "—": "-",  # em dash
        "−": "-",  # minus sign
        "×": "*",  # multiplication sign
        "·": "*",  # middle dot
        "‘": "'",  # left single quotation mark
        "’": "'",  # right single quotation mark
        "“": '"',  # left double quotation mark
        "”": '"',  # right double quotation mark
    }
)


@dataclass(frozen=True)
class Claim:
    statement: str
    passage_id: str
    verbatim_quote: str


@dataclass(frozen=True)
class DroppedClaim:
    claim: Claim
    reason: str  # "unknown_passage" | "quote_too_short" | "quote_not_found"


@dataclass(frozen=True)
class GuardedAnswer:
    status: Status
    answer_markdown: str
    claims: list[Claim]  # kept claims only
    dropped: list[DroppedClaim]
    conflict_note: str | None
    page_jump: int | None  # page to open


def parse_model_output(raw: dict) -> tuple[Status, str, list[Claim], str | None]:
    # Model output is untrusted: anything of the wrong shape is replaced or skipped, never raised on.
    if not isinstance(raw, dict):
        raw = {}

    status = raw.get("status")
    if not isinstance(status, str) or status not in _STATUSES:
        status = "insufficient_evidence"

    answer = raw.get("answer_markdown")
    if not isinstance(answer, str):
        answer = ""

    claims: list[Claim] = []
    raw_claims = raw.get("claims")
    if isinstance(raw_claims, list):
        for item in raw_claims:
            if not isinstance(item, dict):
                continue
            statement = item.get("statement")
            passage_id = item.get("passage_id")
            quote = item.get("verbatim_quote")
            if isinstance(statement, str) and isinstance(passage_id, str) and isinstance(quote, str):
                claims.append(Claim(statement=statement, passage_id=passage_id, verbatim_quote=quote))

    conflict_note = raw.get("conflict_note")
    if not isinstance(conflict_note, str):
        conflict_note = None

    return cast(Status, status), answer, claims, conflict_note


def normalize_for_match(s: str) -> str:
    # Makes a quote comparable to the stored text: the same characters in both, one space between words.
    return " ".join(s.lower().translate(_CHAR_MAP).split())


def guard(raw: dict, evidence: list[Evidence]) -> GuardedAnswer:
    model_status = raw.get("status") if isinstance(raw, dict) else None
    status, answer, claims, conflict_note = parse_model_output(raw)
    passages = {passage.passage_id: passage for passage in evidence}

    kept: list[Claim] = []
    dropped: list[DroppedClaim] = []
    for claim in claims:
        passage = passages.get(claim.passage_id)
        if passage is None:
            dropped.append(DroppedClaim(claim, "unknown_passage"))
            continue
        quote = normalize_for_match(claim.verbatim_quote)
        if len(quote) < MIN_QUOTE_CHARS:
            dropped.append(DroppedClaim(claim, "quote_too_short"))
            continue
        passage_text = normalize_for_match(passage.text)
        # partial_ratio aligns the SHORTER string inside the longer one, so a "quote" made of the
        # whole passage plus invented text would score 100. A verbatim quote cannot be longer
        # than its passage.
        if len(quote) > len(passage_text) or fuzz.partial_ratio(quote, passage_text) < MIN_SCORE:
            dropped.append(DroppedClaim(claim, "quote_not_found"))
            continue
        kept.append(claim)

    if status == "supported" and not kept:
        status = "insufficient_evidence"
    if status == "conflicting_sources":
        cited = {claim.passage_id for claim in kept}
        if len(kept) < 2 or len(cited) < 2:
            status = "insufficient_evidence"
    if status != "conflicting_sources":
        conflict_note = None

    if status == "insufficient_evidence" and model_status != "insufficient_evidence":
        answer = INSUFFICIENT_MESSAGE

    if kept:
        page_jump = passages[kept[0].passage_id].page_number
    elif evidence:
        page_jump = evidence[0].page_number
    else:
        page_jump = None

    return GuardedAnswer(
        status=status,
        answer_markdown=answer,
        claims=kept,
        dropped=dropped,
        conflict_note=conflict_note,
        page_jump=page_jump,
    )
