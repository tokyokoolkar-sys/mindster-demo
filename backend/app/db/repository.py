import re
import sqlite3
import uuid
from contextlib import contextmanager
from collections.abc import Iterator

import sqlite_vec

EMBEDDING_DIM = 768

# Tables that are not course data, or that are FTS/vec internals and get counted through their parent.
_NON_COURSE_TABLES = {"users", "sessions"}
_SHADOW_SUFFIXES = ("_config", "_data", "_idx", "_docsize", "_content")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


@contextmanager
def _write_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    # BEGIN IMMEDIATE takes the write lock up front, so a check-then-write cannot
    # be interleaved with another writer.
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


def _check_embedding(embedding: list[float]) -> None:
    if len(embedding) != EMBEDDING_DIM:
        raise ValueError(f"embedding must have {EMBEDDING_DIM} floats, got {len(embedding)}")


def create_user(conn: sqlite3.Connection, email: str, display_name: str, password_hash: str) -> str:
    user_id = new_id("u")
    with _write_transaction(conn):
        conn.execute(
            "INSERT INTO users (id, email, display_name, password_hash) VALUES (?, ?, ?, ?)",
            (user_id, email, display_name, password_hash),
        )
    return user_id


def create_course(conn: sqlite3.Connection, user_id: str, title: str, code: str) -> str:
    course_id = new_id("c")
    with _write_transaction(conn):
        conn.execute(
            "INSERT INTO courses (id, user_id, title, code) VALUES (?, ?, ?, ?)",
            (course_id, user_id, title, code),
        )
    return course_id


def get_course(conn: sqlite3.Connection, user_id: str, course_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM courses WHERE id = ? AND user_id = ?",
        (course_id, user_id),
    ).fetchone()


def list_courses(conn: sqlite3.Connection, user_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM courses WHERE user_id = ? ORDER BY created_at, id",
        (user_id,),
    ).fetchall()


def create_source_version(conn: sqlite3.Connection, user_id: str, course_id: str) -> str:
    if get_course(conn, user_id, course_id) is None:
        raise LookupError(f"course {course_id!r} not found for user {user_id!r}")
    version_id = new_id("sv")
    with _write_transaction(conn):
        # Computing the next number inside the INSERT keeps it a single statement.
        conn.execute(
            "INSERT INTO source_versions (id, course_id, user_id, version_number, status) "
            "SELECT ?, ?, ?, COALESCE(MAX(version_number), 0) + 1, 'processing' "
            "FROM source_versions WHERE course_id = ?",
            (version_id, course_id, user_id, course_id),
        )
    return version_id


def activate_source_version(conn: sqlite3.Connection, user_id: str, course_id: str, version_id: str) -> None:
    with _write_transaction(conn):
        course = conn.execute(
            "SELECT active_source_version_id FROM courses WHERE id = ? AND user_id = ?",
            (course_id, user_id),
        ).fetchone()
        if course is None:
            raise LookupError(f"course {course_id!r} not found for user {user_id!r}")
        version = conn.execute(
            "SELECT id FROM source_versions WHERE id = ? AND course_id = ? AND user_id = ?",
            (version_id, course_id, user_id),
        ).fetchone()
        if version is None:
            raise LookupError(f"source version {version_id!r} not found in course {course_id!r}")

        previous_id = course["active_source_version_id"]
        if previous_id is not None and previous_id != version_id:
            conn.execute("UPDATE source_versions SET status = 'superseded' WHERE id = ?", (previous_id,))
        conn.execute("UPDATE source_versions SET status = 'ready' WHERE id = ?", (version_id,))
        conn.execute(
            "UPDATE courses SET active_source_version_id = ? WHERE id = ? AND user_id = ?",
            (version_id, course_id, user_id),
        )


def add_source_file(
    conn: sqlite3.Connection,
    user_id: str,
    course_id: str,
    version_id: str,
    filename: str,
    storage_path: str,
    sha256: str,
    page_count: int,
) -> str:
    file_id = new_id("sf")
    with _write_transaction(conn):
        inserted = conn.execute(
            "INSERT INTO source_files "
            "(id, source_version_id, course_id, user_id, filename, storage_path, sha256, page_count) "
            "SELECT ?, ?, ?, ?, ?, ?, ?, ? "
            "WHERE EXISTS (SELECT 1 FROM source_versions WHERE id = ? AND course_id = ? AND user_id = ?)",
            (
                file_id, version_id, course_id, user_id, filename, storage_path, sha256, page_count,
                version_id, course_id, user_id,
            ),
        ).rowcount
        if inserted == 0:
            raise LookupError(f"source version {version_id!r} not found in course {course_id!r}")
    return file_id


def insert_passage(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    course_id: str,
    version_id: str,
    file_id: str,
    page_number: int,
    chunk_index: int,
    raw_text: str,
    normalized_latex_text: str,
    token_count: int,
    embedding: list[float] | None,
    has_unreadable_formula: bool = False,
) -> str:
    if embedding is not None:
        _check_embedding(embedding)
    with _write_transaction(conn):
        # file_idx is the file's position among this version's files, so passage ids stay
        # stable for a given upload order. The lookup also checks the file belongs to the caller.
        file_ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM source_files "
                "WHERE source_version_id = ? AND course_id = ? AND user_id = ? "
                "ORDER BY created_at, id",
                (version_id, course_id, user_id),
            )
        ]
        if file_id not in file_ids:
            raise LookupError(f"source file {file_id!r} not found in source version {version_id!r}")
        file_idx = file_ids.index(file_id)

        # Passage ids are a global primary key, so use the full random part of the version id.
        passage_id = f"p_{version_id.removeprefix('sv_')}_{file_idx}_{page_number}_{chunk_index}"
        conn.execute(
            "INSERT INTO passages (id, source_version_id, source_file_id, course_id, user_id, "
            "page_number, chunk_index, raw_text, normalized_latex_text, token_count, has_unreadable_formula) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                passage_id, version_id, file_id, course_id, user_id,
                page_number, chunk_index, raw_text, normalized_latex_text, token_count,
                int(has_unreadable_formula),
            ),
        )
        conn.execute(
            "INSERT INTO passages_fts "
            "(passage_id, user_id, course_id, source_version_id, normalized_latex_text) "
            "VALUES (?, ?, ?, ?, ?)",
            (passage_id, user_id, course_id, version_id, normalized_latex_text),
        )
        if embedding is not None:
            conn.execute(
                "INSERT INTO passages_vec (passage_id, course_id, user_id, source_version_id, embedding) "
                "VALUES (?, ?, ?, ?, ?)",
                (passage_id, course_id, user_id, version_id, sqlite_vec.serialize_float32(embedding)),
            )
    return passage_id


def get_passage(conn: sqlite3.Connection, user_id: str, course_id: str, passage_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM passages WHERE id = ? AND user_id = ? AND course_id = ?",
        (passage_id, user_id, course_id),
    ).fetchone()


def search_fts(
    conn: sqlite3.Connection,
    user_id: str,
    course_id: str,
    version_id: str,
    query: str,
    k: int = 10,
) -> list[tuple[str, float]]:
    # User text is not FTS5 syntax. Keep only word tokens and quote each one, so
    # punctuation like parentheses, quotes or AND/OR operators cannot break the MATCH.
    tokens = re.findall(r"\w+", query)
    if not tokens:
        return []
    match_expr = " OR ".join(f'"{token}"' for token in tokens)
    rows = conn.execute(
        "SELECT passage_id, bm25(passages_fts) AS score FROM passages_fts "
        "WHERE passages_fts MATCH ? AND user_id = ? AND course_id = ? AND source_version_id = ? "
        "ORDER BY bm25(passages_fts) LIMIT ?",
        (match_expr, user_id, course_id, version_id, k),
    ).fetchall()
    return [(row["passage_id"], row["score"]) for row in rows]


def search_vec(
    conn: sqlite3.Connection,
    user_id: str,
    course_id: str,
    version_id: str,
    embedding: list[float],
    k: int = 10,
) -> list[tuple[str, float]]:
    _check_embedding(embedding)
    rows = conn.execute(
        "SELECT passage_id, distance FROM passages_vec "
        "WHERE embedding MATCH ? AND k = ? AND course_id = ? AND user_id = ? AND source_version_id = ? "
        "ORDER BY distance",
        (sqlite_vec.serialize_float32(embedding), k, course_id, user_id, version_id),
    ).fetchall()
    return [(row["passage_id"], row["distance"]) for row in rows]


def count_rows_for_course(conn: sqlite3.Connection, course_id: str) -> dict[str, int]:
    table_names = [
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if not row["name"].startswith("sqlite_")
    ]
    counts: dict[str, int] = {}
    for name in table_names:
        if name in _NON_COURSE_TABLES or "_fts_" in name or "_vec_" in name:
            continue
        if name.endswith(_SHADOW_SUFFIXES):
            continue
        if name == "courses":
            query = 'SELECT COUNT(*) FROM "courses" WHERE id = ?'
        else:
            columns = {row["name"] for row in conn.execute(f'PRAGMA table_info("{name}")')}
            if "course_id" not in columns:
                continue
            query = f'SELECT COUNT(*) FROM "{name}" WHERE course_id = ?'
        counts[name] = conn.execute(query, (course_id,)).fetchone()[0]
    return counts
