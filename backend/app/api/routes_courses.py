"""Course routes: courses, their source files and passages, the concept graph and edge review.

Every route here takes CourseDep, so a course that is missing or owned by someone else is a 404.
"""

import heapq
import sqlite3
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import ConnDep, CourseDep, OptionalLlmDep, Settings, SettingsDep, UserDep
from app.db import repository
from app.db.delete_course import delete_course
from app.ingestion.ingest import IngestResult, ingest_upload
from app.ingestion.pdf_pipeline import MAX_FILE_BYTES, MAX_FILES, UploadRejected, render_page_png
from app.llm.gemini_client import GeminiClient

router = APIRouter()

READ_CHUNK_BYTES = 1024 * 1024
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class CourseBody(BaseModel):
    title: Title
    code: Code


class PassageEditBody(BaseModel):
    normalized_latex_text: str = Field(min_length=1, max_length=8000)


class EdgeReviewBody(BaseModel):
    review_status: Literal["approved", "rejected"]
    reviewer_note: str | None = Field(default=None, max_length=500)


# Edge columns shared by the graph and the edge PATCH response. evidence_page is null only if the
# evidence passage has been removed.
_EDGE_SELECT = (
    "SELECT e.id, e.from_concept_id, e.to_concept_id, e.edge_type, e.review_status, e.confidence, "
    "e.evidence_passage_id, p.page_number AS evidence_page, e.reviewer_note "
    "FROM prerequisite_edges e LEFT JOIN passages p ON p.id = e.evidence_passage_id"
)


def _course_json(course: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": course["id"],
        "title": course["title"],
        "code": course["code"],
        "active_source_version_id": course["active_source_version_id"],
    }


def _passage_json(passage: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": passage["id"],
        "page_number": passage["page_number"],
        "chunk_index": passage["chunk_index"],
        "normalized_latex_text": passage["normalized_latex_text"],
        "formula_review_status": passage["formula_review_status"],
        "source_file_id": passage["source_file_id"],
    }


def _owned_version(conn: sqlite3.Connection, user_id: str, course_id: str, version_id: str) -> sqlite3.Row:
    version = conn.execute(
        "SELECT * FROM source_versions WHERE id = ? AND course_id = ? AND user_id = ?",
        (version_id, course_id, user_id),
    ).fetchone()
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found. Open the course again and retry.")
    return version


def _read_upload(upload: UploadFile) -> bytes:
    # Stops reading as soon as the limit is passed, so one oversized file cannot fill memory.
    name = upload.filename or "upload.pdf"
    chunks: list[bytes] = []
    size = 0
    while chunk := upload.file.read(READ_CHUNK_BYTES):
        size += len(chunk)
        if size > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{name} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB. "
                    "Split the file or compress it, then upload again."
                ),
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _ingest_with_embeddings(
    conn: sqlite3.Connection,
    llm: GeminiClient | None,
    *,
    user_id: str,
    course_id: str,
    files: list[tuple[str, bytes]],
    data_root: str,
) -> tuple[IngestResult, bool]:
    if llm is None:
        return ingest_upload(conn, user_id=user_id, course_id=course_id, files=files, data_root=data_root), False

    embedding_failed = False

    def embed_fn(texts: list[str]) -> list[list[float]]:
        nonlocal embedding_failed
        try:
            return llm.embed_documents(user_id, course_id, texts)
        except Exception:
            embedding_failed = True
            raise

    try:
        result = ingest_upload(
            conn, user_id=user_id, course_id=course_id, files=files, data_root=data_root, embed_fn=embed_fn
        )
        return result, True
    except Exception:
        if not embedding_failed:
            raise
    # The failed attempt's version was removed by ingest_upload. Lexical search still works without vectors.
    result = ingest_upload(conn, user_id=user_id, course_id=course_id, files=files, data_root=data_root)
    return result, False


def _owned_file_path(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    user_id: str,
    course_id: str,
    version_id: str,
    file_id: str,
) -> Path:
    row = conn.execute(
        "SELECT storage_path FROM source_files WHERE id = ? AND source_version_id = ? AND course_id = ? AND user_id = ?",
        (file_id, version_id, course_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="File not found in this version.")
    # The stored path must sit inside DATA_ROOT, so a bad stored path cannot be used to read other files.
    root = Path(settings.data_root).resolve()
    path = Path(row["storage_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found in this version.")
    return path


def _outline(concepts: list[sqlite3.Row], edges: list[sqlite3.Row]) -> str:
    # Kahn's algorithm over approved 'requires' edges. Ready concepts come out by name, so ties are stable.
    names = {concept["id"]: concept["name"] for concept in concepts}
    prerequisites: dict[str, set[str]] = {concept_id: set() for concept_id in names}
    dependents: dict[str, set[str]] = {concept_id: set() for concept_id in names}
    for edge in edges:
        if edge["edge_type"] == "requires" and edge["review_status"] == "approved":
            prerequisites[edge["to_concept_id"]].add(edge["from_concept_id"])
            dependents[edge["from_concept_id"]].add(edge["to_concept_id"])

    waiting = {concept_id: len(required) for concept_id, required in prerequisites.items()}
    ready = [(names[concept_id], concept_id) for concept_id, count in waiting.items() if count == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        _, concept_id = heapq.heappop(ready)
        order.append(concept_id)
        for dependent_id in dependents[concept_id]:
            waiting[dependent_id] -= 1
            if waiting[dependent_id] == 0:
                heapq.heappush(ready, (names[dependent_id], dependent_id))

    # Concepts on an approved cycle never become ready. They are listed last, by name, so none disappear.
    placed = set(order)
    order.extend(sorted((concept_id for concept_id in names if concept_id not in placed), key=names.__getitem__))

    lines = []
    for concept_id in order:
        required = ", ".join(sorted(names[prerequisite_id] for prerequisite_id in prerequisites[concept_id]))
        lines.append(f"{names[concept_id]} (requires: {required or 'none'})")
    return "\n".join(lines)


@router.get("")
def list_courses(user: UserDep, conn: ConnDep) -> list[dict[str, Any]]:
    return [_course_json(course) for course in repository.list_courses(conn, user["id"])]


@router.post("", status_code=201)
def create_course(body: CourseBody, user: UserDep, conn: ConnDep) -> dict[str, Any]:
    course_id = repository.create_course(conn, user["id"], body.title, body.code)
    return {"id": course_id, "title": body.title, "code": body.code, "active_source_version_id": None}


@router.get("/{course_id}")
def get_course(course: CourseDep, user: UserDep, conn: ConnDep) -> dict[str, Any]:
    versions = conn.execute(
        "SELECT id, version_number, status, total_pages, total_concepts FROM source_versions "
        "WHERE course_id = ? AND user_id = ? ORDER BY version_number DESC",
        (course["id"], user["id"]),
    ).fetchall()
    files: list[sqlite3.Row] = []
    if course["active_source_version_id"] is not None:
        files = conn.execute(
            "SELECT id, filename, page_count FROM source_files "
            "WHERE source_version_id = ? AND course_id = ? AND user_id = ? ORDER BY created_at, id",
            (course["active_source_version_id"], course["id"], user["id"]),
        ).fetchall()
    return {
        **_course_json(course),
        "versions": [dict(version) for version in versions],
        "files": [dict(file) for file in files],
    }


@router.delete("/{course_id}", status_code=204)
def remove_course(course: CourseDep, user: UserDep, conn: ConnDep, settings: SettingsDep) -> Response:
    if not delete_course(conn, user["id"], course["id"], settings.data_root):
        raise HTTPException(status_code=404, detail="Course not found.")
    return Response(status_code=204)


@router.post("/{course_id}/versions/upload", status_code=201)
def upload_version(
    course: CourseDep,
    user: UserDep,
    conn: ConnDep,
    settings: SettingsDep,
    llm: OptionalLlmDep,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> dict[str, Any]:
    uploads = files or []
    # Counted before any bytes are read, so a request with many file parts is not read in full.
    if len(uploads) > MAX_FILES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"You uploaded {len(uploads)} files; the limit is {MAX_FILES}. "
                "Remove some files and upload again."
            ),
        )
    contents = [(upload.filename or "upload.pdf", _read_upload(upload)) for upload in uploads]

    try:
        result, embeddings = _ingest_with_embeddings(
            conn,
            llm,
            user_id=user["id"],
            course_id=course["id"],
            files=contents,
            data_root=settings.data_root,
        )
    except UploadRejected as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    status = conn.execute("SELECT status FROM source_versions WHERE id = ?", (result.version_id,)).fetchone()["status"]
    return {
        "version_id": result.version_id,
        "status": status,
        "total_pages": result.total_pages,
        "passage_count": len(result.passage_ids),
        "flagged_passage_ids": result.flagged_passage_ids,
        "embeddings": embeddings,
    }


@router.get("/{course_id}/versions/{version_id}/files/{file_id}")
def download_file(
    course: CourseDep, user: UserDep, conn: ConnDep, settings: SettingsDep, version_id: str, file_id: str
) -> FileResponse:
    path = _owned_file_path(
        conn, settings, user_id=user["id"], course_id=course["id"], version_id=version_id, file_id=file_id
    )
    return FileResponse(path, media_type="application/pdf")


@router.get("/{course_id}/versions/{version_id}/pages/{page_number}.png")
def page_png(
    course: CourseDep,
    user: UserDep,
    conn: ConnDep,
    settings: SettingsDep,
    version_id: str,
    page_number: int,
    file_id: str,
) -> Response:
    path = _owned_file_path(
        conn, settings, user_id=user["id"], course_id=course["id"], version_id=version_id, file_id=file_id
    )
    try:
        png = render_page_png(path.read_bytes(), page_number)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Page not found in this file.") from error
    return Response(content=png, media_type="image/png")


@router.get("/{course_id}/versions/{version_id}/passages")
def list_passages(
    course: CourseDep, user: UserDep, conn: ConnDep, version_id: str, flagged: bool
) -> list[dict[str, Any]]:
    _owned_version(conn, user["id"], course["id"], version_id)
    rows = conn.execute(
        "SELECT * FROM passages WHERE source_version_id = ? AND course_id = ? AND user_id = ? "
        "AND (formula_review_status = 'flagged') = ? ORDER BY page_number, chunk_index",
        (version_id, course["id"], user["id"], flagged),
    ).fetchall()
    return [_passage_json(row) for row in rows]


@router.patch("/{course_id}/versions/{version_id}/passages/{passage_id}")
def edit_passage(
    body: PassageEditBody,
    course: CourseDep,
    user: UserDep,
    conn: ConnDep,
    version_id: str,
    passage_id: str,
) -> dict[str, Any]:
    version = _owned_version(conn, user["id"], course["id"], version_id)
    if version["status"] == "superseded":
        raise HTTPException(
            status_code=409,
            detail="This version was replaced by a newer upload, so it can no longer be edited. "
            "Edit the current version instead.",
        )
    scope = (version_id, course["id"], user["id"])

    # The passage row and its search index row change together, or not at all.
    with conn:
        updated = conn.execute(
            "UPDATE passages SET normalized_latex_text = ?, formula_review_status = 'corrected' "
            "WHERE id = ? AND source_version_id = ? AND course_id = ? AND user_id = ?",
            (body.normalized_latex_text, passage_id, *scope),
        ).rowcount
        if updated == 0:
            raise HTTPException(status_code=404, detail="Passage not found in this version.")
        conn.execute(
            "UPDATE passages_fts SET normalized_latex_text = ? "
            "WHERE passage_id = ? AND source_version_id = ? AND course_id = ? AND user_id = ?",
            (body.normalized_latex_text, passage_id, *scope),
        )

    # Activation takes its own write transaction, so it runs after the commit above.
    still_flagged = conn.execute(
        "SELECT COUNT(*) FROM passages WHERE source_version_id = ? AND course_id = ? AND user_id = ? "
        "AND formula_review_status = 'flagged'",
        scope,
    ).fetchone()[0]
    if still_flagged == 0 and version["status"] == "needs_formula_review":
        repository.activate_source_version(conn, user["id"], course["id"], version_id)

    passage = conn.execute(
        "SELECT * FROM passages WHERE id = ? AND source_version_id = ? AND course_id = ? AND user_id = ?",
        (passage_id, *scope),
    ).fetchone()
    status = conn.execute(
        "SELECT status FROM source_versions WHERE id = ? AND course_id = ? AND user_id = ?",
        (version_id, course["id"], user["id"]),
    ).fetchone()["status"]
    return {**_passage_json(passage), "version_status": status}


@router.get("/{course_id}/graph")
def course_graph(course: CourseDep, user: UserDep, conn: ConnDep) -> dict[str, Any]:
    version_id = course["active_source_version_id"]
    if version_id is None:
        return {"concepts": [], "edges": [], "outline": ""}
    scope = (version_id, course["id"], user["id"])
    concepts = conn.execute(
        "SELECT c.id, c.slug, c.name, c.summary, c.review_status, p.page_number AS page "
        "FROM concepts c LEFT JOIN passages p ON p.id = c.canonical_passage_id "
        "WHERE c.source_version_id = ? AND c.course_id = ? AND c.user_id = ? ORDER BY c.name, c.id",
        scope,
    ).fetchall()
    edges = conn.execute(
        _EDGE_SELECT + " WHERE e.source_version_id = ? AND e.course_id = ? AND e.user_id = ? ORDER BY e.id",
        scope,
    ).fetchall()
    return {
        "concepts": [dict(concept) for concept in concepts],
        "edges": [dict(edge) for edge in edges],
        "outline": _outline(concepts, edges),
    }


@router.patch("/{course_id}/versions/{version_id}/edges/{edge_id}")
def review_edge(
    body: EdgeReviewBody,
    course: CourseDep,
    user: UserDep,
    conn: ConnDep,
    version_id: str,
    edge_id: str,
) -> dict[str, Any]:
    _owned_version(conn, user["id"], course["id"], version_id)
    scope = (version_id, course["id"], user["id"])
    with conn:
        updated = conn.execute(
            "UPDATE prerequisite_edges SET review_status = ?, reviewer_note = ? "
            "WHERE id = ? AND source_version_id = ? AND course_id = ? AND user_id = ?",
            (body.review_status, body.reviewer_note, edge_id, *scope),
        ).rowcount
    if updated == 0:
        raise HTTPException(status_code=404, detail="Edge not found in this version.")
    edge = conn.execute(
        _EDGE_SELECT + " WHERE e.id = ? AND e.source_version_id = ? AND e.course_id = ? AND e.user_id = ?",
        (edge_id, *scope),
    ).fetchone()
    return dict(edge)


@router.get("/{course_id}/outline")
def course_outline(course: CourseDep, conn: ConnDep) -> dict[str, Any]:
    """Chapters with their materials, for the sidebar. Uploaded PDFs that no material points at are listed
    as the student's own, unfiled, while the course has no chapters (the demo's materials already open its PDF)."""
    cid, uid = course["id"], course["user_id"]
    chapters = [dict(r) for r in conn.execute(
        "SELECT id, number, title, page_from, page_to FROM course_chapters WHERE course_id = ? AND user_id = ? ORDER BY number", (cid, uid))]
    mats = [dict(r) | {"synced": bool(r["synced"]), "is_new": bool(r["is_new"]), "is_demo": bool(r["is_demo"])} for r in conn.execute(
        "SELECT id, chapter_id, title, kind, origin, synced, is_new, source_file_id, page_from, is_demo FROM course_materials "
        "WHERE course_id = ? AND user_id = ? ORDER BY sort", (cid, uid))]
    linked = {m["source_file_id"] for m in mats if m["source_file_id"]}
    for f in conn.execute("SELECT id, filename FROM source_files WHERE course_id = ? AND user_id = ? ORDER BY created_at", (cid, uid)):
        if f["id"] not in linked and not chapters:
            mats.append({"id": f"file-{f['id']}", "chapter_id": None, "title": f["filename"], "kind": "doc", "origin": "mine",
                         "synced": False, "is_new": False, "source_file_id": f["id"], "page_from": 1, "is_demo": False})
    for ch in chapters:
        ch["materials"] = [m for m in mats if m["chapter_id"] == ch["id"]]
    return {"chapters": chapters, "unfiled": [m for m in mats if m["chapter_id"] is None]}
