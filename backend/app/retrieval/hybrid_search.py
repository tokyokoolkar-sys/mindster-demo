import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from app.db import repository

logger = logging.getLogger(__name__)

QueryEmbedFn = Callable[[str], list[float]]  # returns 768 floats

RRF_K = 60
LEX_K = 10
VEC_K = 10
TOP_N = 5


@dataclass(frozen=True)
class Evidence:
    label: str  # "P1".."P5" in rank order
    passage_id: str
    page_number: int
    text: str  # normalized_latex_text
    score: float  # RRF score


def _fuse(ranked_lists: list[list[str]]) -> list[tuple[str, float]]:
    # Reciprocal rank fusion: each list adds 1 / (RRF_K + rank) with rank counted from 1.
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, passage_id in enumerate(ranked, start=1):
            scores[passage_id] = scores.get(passage_id, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def retrieve(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    course_id: str,
    version_id: str,
    query: str,
    embed_query: QueryEmbedFn | None,
) -> list[Evidence]:
    lexical = repository.search_fts(conn, user_id, course_id, version_id, query, k=LEX_K)
    ranked_lists: list[list[str]] = [[passage_id for passage_id, _ in lexical]]

    if embed_query is not None:
        try:
            query_vector = embed_query(query)
        except Exception:
            # Lexical results still answer the question; the vector list is only an extra signal.
            logger.warning("query embedding failed; continuing lexical-only", exc_info=True)
        else:
            vector = repository.search_vec(conn, user_id, course_id, version_id, query_vector, k=VEC_K)
            ranked_lists.append([passage_id for passage_id, _ in vector])

    fused = _fuse(ranked_lists)[:TOP_N]

    evidence: list[Evidence] = []
    for passage_id, score in fused:
        row = repository.get_passage(conn, user_id, course_id, passage_id)
        if row is None:
            continue
        evidence.append(
            Evidence(
                label=f"P{len(evidence) + 1}",
                passage_id=passage_id,
                page_number=row["page_number"],
                text=row["normalized_latex_text"],
                score=score,
            )
        )
    return evidence
