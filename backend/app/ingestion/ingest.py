import hashlib
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.db import repository
from app.ingestion.chunker import chunk_pages
from app.ingestion.pdf_pipeline import extract_pages, validate_upload

EmbedFn = Callable[[list[str]], list[list[float]]]


@dataclass(frozen=True)
class IngestResult:
    version_id: str
    passage_ids: list[str]
    flagged_passage_ids: list[str]
    total_pages: int


def ingest_upload(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    course_id: str,
    files: list[tuple[str, bytes]],
    data_root: str,
    embed_fn: EmbedFn | None = None,
) -> IngestResult:
    validate_upload(files)
    version_id = repository.create_source_version(conn, user_id, course_id)

    # Paths this call created. A file that already existed belongs to an earlier version
    # with the same content, so a failed upload must not remove it.
    written: list[Path] = []
    try:
        return _ingest_files(
            conn,
            user_id=user_id,
            course_id=course_id,
            version_id=version_id,
            files=files,
            data_root=data_root,
            embed_fn=embed_fn,
            written=written,
        )
    except BaseException:
        _discard_version(conn, user_id, version_id, written)
        raise


def _ingest_files(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    course_id: str,
    version_id: str,
    files: list[tuple[str, bytes]],
    data_root: str,
    embed_fn: EmbedFn | None,
    written: list[Path],
) -> IngestResult:
    passage_ids: list[str] = []
    flagged_passage_ids: list[str] = []
    total_pages = 0

    for filename, data in files:
        sha = hashlib.sha256(data).hexdigest()
        path = Path(data_root) / user_id / course_id / f"{sha}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.exists()
        path.write_bytes(data)
        if not existed:
            written.append(path)

        pages = extract_pages(data)
        file_id = repository.add_source_file(
            conn, user_id, course_id, version_id, filename, str(path), sha, len(pages)
        )
        total_pages += len(pages)

        chunks = chunk_pages(pages)
        vectors = _embed_chunks(embed_fn, [chunk.text for chunk in chunks])
        flags_by_page = {page.page_number: page.formula_flags for page in pages}

        for chunk, vector in zip(chunks, vectors):
            has_flag = bool(flags_by_page[chunk.page_number])
            passage_id = repository.insert_passage(
                conn,
                user_id=user_id,
                course_id=course_id,
                version_id=version_id,
                file_id=file_id,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                raw_text=chunk.text,
                normalized_latex_text=chunk.text,
                token_count=chunk.token_count,
                embedding=vector,
                has_unreadable_formula=has_flag,
            )
            passage_ids.append(passage_id)
            if has_flag:
                flagged_passage_ids.append(passage_id)

    with conn:
        for passage_id in flagged_passage_ids:
            conn.execute(
                "UPDATE passages SET formula_review_status = 'flagged' WHERE id = ? AND user_id = ? AND course_id = ?",
                (passage_id, user_id, course_id),
            )
        # A version with flagged passages waits for review and is not activated.
        status = "needs_formula_review" if flagged_passage_ids else "processing"
        conn.execute(
            "UPDATE source_versions SET total_pages = ?, status = ? WHERE id = ? AND user_id = ?",
            (total_pages, status, version_id, user_id),
        )
    if not flagged_passage_ids:
        repository.activate_source_version(conn, user_id, course_id, version_id)

    return IngestResult(
        version_id=version_id,
        passage_ids=passage_ids,
        flagged_passage_ids=flagged_passage_ids,
        total_pages=total_pages,
    )


def _embed_chunks(embed_fn: EmbedFn | None, texts: list[str]) -> list[list[float] | None]:
    if embed_fn is None or not texts:
        return [None] * len(texts)
    vectors = embed_fn(texts)
    if len(vectors) != len(texts):
        raise ValueError(f"embed_fn returned {len(vectors)} vectors for {len(texts)} chunks")
    return list(vectors)


def _discard_version(
    conn: sqlite3.Connection, user_id: str, version_id: str, written: list[Path]
) -> None:
    # Deleting the version cascades to its files and passages. The passages_ad trigger
    # clears their FTS and vec rows.
    if conn.in_transaction:
        conn.rollback()
    with conn:
        conn.execute("DELETE FROM source_versions WHERE id = ? AND user_id = ?", (version_id, user_id))
    for path in written:
        path.unlink(missing_ok=True)
