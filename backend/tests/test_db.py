import random
import sys
from pathlib import Path

import pytest

# `uv run pytest` does not put the backend folder on sys.path, and the project is not installed.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.delete_course import delete_course
from app.db.repository import (
    activate_source_version,
    add_source_file,
    count_rows_for_course,
    create_course,
    create_source_version,
    create_user,
    get_course,
    get_passage,
    insert_passage,
    search_fts,
    search_vec,
)
from app.db.session import connect

EMBEDDING_DIM = 768


def random_embedding(seed: int) -> list[float]:
    rng = random.Random(seed)
    return [rng.uniform(-1.0, 1.0) for _ in range(EMBEDDING_DIM)]


@pytest.fixture
def conn(tmp_path):
    # A file database, not :memory:, so WAL is exercised.
    connection = connect(str(tmp_path / "mindster.db"))
    yield connection
    connection.close()


def add_passages(conn, user_id, course_id, version_id, file_id, seed, count=3):
    passage_ids = []
    for chunk_index in range(count):
        passage_ids.append(
            insert_passage(
                conn,
                user_id=user_id,
                course_id=course_id,
                version_id=version_id,
                file_id=file_id,
                page_number=1,
                chunk_index=chunk_index,
                raw_text=f"The chain rule says d/dx f(g(x)) = f'(g(x)) g'(x). chunk {chunk_index}",
                normalized_latex_text=f"the chain rule for composition, chunk {chunk_index}",
                token_count=12,
                embedding=random_embedding(seed + chunk_index),
            )
        )
    return passage_ids


def seed_course(conn, user_id, title, seed):
    course_id = create_course(conn, user_id, title, code=title.upper())
    version_id = create_source_version(conn, user_id, course_id)
    file_id = add_source_file(
        conn, user_id, course_id, version_id, "notes.pdf", f"{user_id}/{course_id}/notes.pdf", "abc123", 1
    )
    passage_ids = add_passages(conn, user_id, course_id, version_id, file_id, seed)
    return course_id, version_id, file_id, passage_ids


def test_connect_enables_foreign_keys_wal_and_vec(conn):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("SELECT vec_version()").fetchone()[0]


def test_user_cannot_read_or_write_another_users_course(conn):
    user_a = create_user(conn, "a@example.com", "A", "hash-a")
    user_b = create_user(conn, "b@example.com", "B", "hash-b")
    a_course, a_version, _, a_passages = seed_course(conn, user_a, "A101", seed=1)
    b_course, b_version, _, b_passages = seed_course(conn, user_b, "B101", seed=500)

    assert get_course(conn, user_b, a_course) is None
    assert get_passage(conn, user_b, a_course, a_passages[0]) is None
    assert get_passage(conn, user_b, b_course, a_passages[0]) is None

    fts_ids = [pid for pid, _ in search_fts(conn, user_b, b_course, b_version, "chain rule")]
    assert sorted(fts_ids) == sorted(b_passages)

    vec_ids = [pid for pid, _ in search_vec(conn, user_b, b_course, b_version, random_embedding(1))]
    assert sorted(vec_ids) == sorted(b_passages)

    with pytest.raises(LookupError):
        create_source_version(conn, user_b, a_course)


def test_activating_a_new_version_supersedes_the_previous_one(conn):
    user = create_user(conn, "u@example.com", "U", "hash")
    course_id = create_course(conn, user, "Calc", code="MATH101")

    v1 = create_source_version(conn, user, course_id)
    file_1 = add_source_file(conn, user, course_id, v1, "v1.pdf", "v1.pdf", "sha1", 1)
    add_passages(conn, user, course_id, v1, file_1, seed=1)
    activate_source_version(conn, user, course_id, v1)

    v2 = create_source_version(conn, user, course_id)
    file_2 = add_source_file(conn, user, course_id, v2, "v2.pdf", "v2.pdf", "sha2", 1)
    add_passages(conn, user, course_id, v2, file_2, seed=100)
    activate_source_version(conn, user, course_id, v2)

    statuses = {
        row["id"]: row["status"]
        for row in conn.execute("SELECT id, status FROM source_versions WHERE course_id = ?", (course_id,))
    }
    assert statuses[v1] == "superseded"
    assert statuses[v2] == "ready"
    assert get_course(conn, user, course_id)["active_source_version_id"] == v2

    v1_hits = search_fts(conn, user, course_id, v1, "chain rule")
    assert len(v1_hits) == 3
    v2_hits = [pid for pid, _ in search_fts(conn, user, course_id, v2, "chain rule")]
    assert v2_hits and not set(v2_hits) & {pid for pid, _ in v1_hits}


def test_delete_course_removes_every_course_row_and_its_folder(conn, tmp_path):
    user_a = create_user(conn, "a@example.com", "A", "hash-a")
    user_b = create_user(conn, "b@example.com", "B", "hash-b")
    a_course, a_version, a_file, a_passages = seed_course(conn, user_a, "A101", seed=1)
    b_course, _, _, _ = seed_course(conn, user_b, "B101", seed=500)

    # Rows in the tables that have no helper, inserted with valid foreign keys.
    conn.execute(
        "INSERT INTO concepts (id, source_version_id, course_id, user_id, slug, name, summary) "
        "VALUES ('k1', ?, ?, ?, 'chain', 'Chain rule', 'Derivative of composition')",
        (a_version, a_course, user_a),
    )
    conn.execute(
        "INSERT INTO problems (id, source_version_id, course_id, user_id, target_concept_id, "
        "prompt_text, reference_sympy_expr) "
        "VALUES ('pr1', ?, ?, ?, 'k1', 'Differentiate sin(x**2)', 'cos(x**2)*2*x')",
        (a_version, a_course, user_a),
    )
    conn.execute(
        "INSERT INTO diagnostic_items (id, concept_id, source_version_id, course_id, user_id, "
        "prompt_text, reference_sympy_expr, evidence_passage_id) "
        "VALUES ('d1', 'k1', ?, ?, ?, 'Differentiate x**2', '2*x', ?)",
        (a_version, a_course, user_a, a_passages[0]),
    )
    conn.execute(
        "INSERT INTO trace_sessions (id, user_id, course_id, source_version_id, problem_id, "
        "target_concept_id, root_student_attempt, state_json, status) "
        "VALUES ('t1', ?, ?, ?, 'pr1', 'k1', '2*x*cos(x**2)', '{}', 'active')",
        (user_a, a_course, a_version),
    )
    conn.execute(
        "INSERT INTO attempts (id, trace_session_id, user_id, course_id, concept_id, step_number, "
        "idempotency_key, student_raw_input, grade_status, grade_method) "
        "VALUES ('at1', 't1', ?, ?, 'k1', 1, 'idem-1', '2*x', 'pass', 'sympy_exact')",
        (user_a, a_course),
    )
    conn.execute(
        "INSERT INTO gaps (id, user_id, course_id, source_version_id, concept_id, trace_session_id, "
        "evidence_passage_id, uncertainty_summary, next_review_at) "
        "VALUES ('g1', ?, ?, ?, 'k1', 't1', ?, 'unsure', '2026-12-01')",
        (user_a, a_course, a_version, a_passages[0]),
    )
    conn.execute(
        "INSERT INTO llm_cache (cache_key, user_id, course_id, operation, model_id, response_json) "
        "VALUES ('ck1', ?, ?, 'extract', 'model-x', '{}')",
        (user_a, a_course),
    )
    conn.execute(
        "INSERT INTO usage_telemetry (user_id, course_id, operation, model_id) "
        "VALUES (?, ?, 'extract', 'model-x')",
        (user_a, a_course),
    )
    conn.commit()

    data_root = tmp_path / "data"
    a_folder = data_root / user_a / a_course
    a_folder.mkdir(parents=True)
    (a_folder / "x.pdf").write_bytes(b"%PDF-1.4")

    before_a = count_rows_for_course(conn, a_course)
    before_b = count_rows_for_course(conn, b_course)
    for table in ("passages", "passages_fts", "passages_vec", "gaps", "attempts", "llm_cache", "usage_telemetry"):
        assert before_a[table] > 0, table

    assert delete_course(conn, user_a, a_course, str(data_root)) is True

    assert all(count == 0 for count in count_rows_for_course(conn, a_course).values())
    for table in ("passages_fts", "passages_vec", "llm_cache", "usage_telemetry", "gaps", "attempts"):
        assert table in count_rows_for_course(conn, a_course)
    assert not a_folder.exists()
    assert count_rows_for_course(conn, b_course) == before_b


def test_delete_course_by_wrong_user_deletes_nothing(conn, tmp_path):
    user_a = create_user(conn, "a@example.com", "A", "hash-a")
    user_b = create_user(conn, "b@example.com", "B", "hash-b")
    a_course, _, _, _ = seed_course(conn, user_a, "A101", seed=1)

    data_root = tmp_path / "data"
    a_folder = data_root / user_a / a_course
    a_folder.mkdir(parents=True)

    before = count_rows_for_course(conn, a_course)

    assert delete_course(conn, user_b, a_course, str(data_root)) is False

    assert count_rows_for_course(conn, a_course) == before
    assert a_folder.exists()


def test_insert_passage_with_wrong_embedding_length_writes_nothing(conn):
    user = create_user(conn, "u@example.com", "U", "hash")
    course_id = create_course(conn, user, "Calc", code="MATH101")
    version_id = create_source_version(conn, user, course_id)
    file_id = add_source_file(conn, user, course_id, version_id, "a.pdf", "a.pdf", "sha", 1)

    with pytest.raises(ValueError):
        insert_passage(
            conn,
            user_id=user,
            course_id=course_id,
            version_id=version_id,
            file_id=file_id,
            page_number=1,
            chunk_index=0,
            raw_text="text",
            normalized_latex_text="text",
            token_count=1,
            embedding=[0.0] * 767,
        )

    assert conn.execute("SELECT COUNT(*) FROM passages").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM passages_fts").fetchone()[0] == 0


def test_fts_query_with_punctuation_and_operators_does_not_raise(conn):
    user = create_user(conn, "u@example.com", "U", "hash")
    course_id, version_id, _, _ = seed_course(conn, user, "Calc", seed=1)

    hits = search_fts(conn, user, course_id, version_id, "f'(x) = \"AND\" OR (")

    assert isinstance(hits, list)


def test_course_survives_closing_and_reopening_the_database(tmp_path):
    db_path = str(tmp_path / "mindster.db")
    first = connect(db_path)
    user = create_user(first, "u@example.com", "U", "hash")
    course_id = create_course(first, user, "Calc", code="MATH101")
    first.close()

    second = connect(db_path)
    try:
        course = get_course(second, user, course_id)
        assert course is not None
        assert course["title"] == "Calc"
    finally:
        second.close()
