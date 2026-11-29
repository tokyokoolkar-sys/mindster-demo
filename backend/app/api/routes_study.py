"""Study Q&A and practice problems for one course. Every answer is checked against the passages it cites."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import ConnDep, CourseDep, LlmDep, OptionalLlmDep, UserDep
from app.llm.gemini_client import BudgetExceeded, GeminiClient, LlmUnavailable
from app.llm.prompts import STUDY_SYSTEM, StudyAnswer, build_study_prompt
from app.retrieval import citation_guard, hybrid_search
from app.retrieval.hybrid_search import QueryEmbedFn

router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def _query_embedder(llm: GeminiClient | None, user_id: str, course_id: str) -> QueryEmbedFn | None:
    # Without a model the search is lexical only; that is a degraded answer, not an error.
    if llm is None:
        return None
    return lambda text: llm.embed_query(user_id, course_id, text)


def _pages_for_ids(text: str | None, pages: dict[str, int]) -> str | None:
    # The model refers to passages by id (seen live); students see page numbers instead.
    if text is None:
        return None
    for passage_id in sorted(pages, key=len, reverse=True):
        text = text.replace(passage_id, f"page {pages[passage_id]}")
    return text


@router.post("/{course_id}/study/ask")
def ask(
    body: AskRequest,
    user: UserDep,
    course: CourseDep,
    conn: ConnDep,
    llm: LlmDep,
    optional_llm: OptionalLlmDep,
) -> dict:
    version_id = course["active_source_version_id"]
    if version_id is None:
        raise HTTPException(status_code=409, detail="This course has no ready sources yet.")

    evidence = hybrid_search.retrieve(
        conn,
        user_id=user["id"],
        course_id=course["id"],
        version_id=version_id,
        query=body.question,
        embed_query=_query_embedder(optional_llm, user["id"], course["id"]),
    )
    if not evidence:
        # Nothing retrieved means nothing to cite, so the model is not called.
        return {
            "status": "insufficient_evidence",
            "answer_markdown": citation_guard.INSUFFICIENT_MESSAGE,
            "claims": [],
            "dropped_count": 0,
            "conflict_note": None,
            "page_jump": None,
            "evidence": [],
            "meta": {"cache_hit": False, "replay": False, "latency_ms": 0, "cost_idr": 0.0, "model_id": None},
        }

    try:
        model, meta = llm.generate(
            user_id=user["id"],
            course_id=course["id"],
            version_id=version_id,
            operation="study_qa",
            system=STUDY_SYSTEM,
            prompt=build_study_prompt(
                body.question,
                [(e.label, e.passage_id, e.page_number, e.text) for e in evidence],
            ),
            schema=StudyAnswer,
        )
    except BudgetExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except LlmUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    guarded = citation_guard.guard(model.model_dump(), evidence)
    pages = {e.passage_id: e.page_number for e in evidence}
    return {
        "status": guarded.status,
        "answer_markdown": guarded.answer_markdown,
        "claims": [
            {
                "statement": claim.statement,
                "passage_id": claim.passage_id,
                "quote": claim.verbatim_quote,
                "page_number": pages[claim.passage_id],
            }
            for claim in guarded.claims
        ],
        "dropped_count": len(guarded.dropped),
        "conflict_note": _pages_for_ids(guarded.conflict_note, pages),
        "page_jump": guarded.page_jump,
        "evidence": [{"label": e.label, "passage_id": e.passage_id, "page_number": e.page_number} for e in evidence],
        "meta": meta,
    }


@router.get("/{course_id}/problems")
def list_problems(
    user: UserDep,
    course: CourseDep,
    conn: ConnDep,
    practice: bool = False,
) -> list[dict]:
    # practice=false lists the root problems, practice=true the practice problems.
    version_id = course["active_source_version_id"]
    if version_id is None:
        return []
    rows = conn.execute(
        "SELECT id, prompt_text, target_concept_id, is_practice FROM problems "
        "WHERE user_id = ? AND course_id = ? AND source_version_id = ? AND is_practice = ? ORDER BY id",
        (user["id"], course["id"], version_id, int(practice)),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "prompt_text": row["prompt_text"],
            "target_concept_id": row["target_concept_id"],
            "is_practice": bool(row["is_practice"]),
        }
        for row in rows
    ]
