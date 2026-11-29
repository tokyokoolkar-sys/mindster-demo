import json
from pathlib import Path

import pytest

from app.db.repository import create_user, get_course, list_courses
from app.db.session import connect
from seeds.calculus_i_content import DIAGNOSTIC_ITEMS, EDGES, PROBLEMS
from seeds.loader import approved_path, load_calculus_pack


@pytest.fixture
def conn(tmp_path):
    # A file database, not :memory:, so WAL is exercised.
    connection = connect(str(tmp_path / "mindster.db"))
    yield connection
    connection.close()


@pytest.fixture
def data_root(tmp_path):
    return str(tmp_path / "data")


def _count(conn, sql, params):
    return conn.execute(sql, params).fetchone()[0]


def _chain_rule_item():
    return next(item for item in DIAGNOSTIC_ITEMS if item.id == "chain-rule-1")


def test_load_creates_ready_active_version_with_approved_pack(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")

    result = load_calculus_pack(conn, user_id=user, data_root=data_root)

    version = conn.execute(
        "SELECT status, total_concepts FROM source_versions WHERE id = ?", (result.version_id,)
    ).fetchone()
    assert version["status"] == "ready"
    assert version["total_concepts"] == 25
    assert get_course(conn, user, result.course_id)["active_source_version_id"] == result.version_id

    scope = (result.course_id,)
    assert _count(conn, "SELECT COUNT(*) FROM concepts WHERE course_id = ? AND review_status = 'approved'", scope) == 25
    assert _count(
        conn,
        "SELECT COUNT(*) FROM prerequisite_edges WHERE course_id = ? "
        "AND edge_type = 'requires' AND review_status = 'approved'",
        scope,
    ) == len(EDGES)
    assert _count(conn, "SELECT COUNT(*) FROM diagnostic_items WHERE course_id = ?", scope) == len(DIAGNOSTIC_ITEMS)
    assert _count(conn, "SELECT COUNT(*) FROM problems WHERE course_id = ?", scope) == len(PROBLEMS)


def test_concept_passages_and_chain_rule_item_match_the_seed(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")
    result = load_calculus_pack(conn, user_id=user, data_root=data_root)

    def canonical_page(slug):
        row = conn.execute(
            "SELECT p.page_number FROM concepts c JOIN passages p ON p.id = c.canonical_passage_id WHERE c.id = ?",
            (result.concept_ids[slug],),
        ).fetchone()
        return row["page_number"]

    assert canonical_page("composite-functions") == 11
    assert canonical_page("chain-rule") == 14

    row = conn.execute(
        "SELECT misconception_rules_json FROM diagnostic_items WHERE id = ?", (result.item_ids["chain-rule-1"],)
    ).fetchone()
    expected = [rule.to_dict() for rule in _chain_rule_item().misconception_rules]
    assert json.loads(row["misconception_rules_json"]) == expected


def test_approved_path_for_chain_rule_is_composite_then_power_then_chain(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")
    result = load_calculus_pack(conn, user_id=user, data_root=data_root)
    chain_rule = result.concept_ids["chain-rule"]

    path = approved_path(
        conn,
        user_id=user,
        course_id=result.course_id,
        version_id=result.version_id,
        target_concept_id=chain_rule,
    )

    assert len(path) == 3
    assert path[-1] == chain_rule
    for prerequisite in path[:-1]:
        edge = conn.execute(
            "SELECT 1 FROM prerequisite_edges WHERE from_concept_id = ? AND to_concept_id = ? "
            "AND edge_type = 'requires' AND review_status = 'approved'",
            (prerequisite, chain_rule),
        ).fetchone()
        assert edge is not None
    slug_by_id = {concept_id: slug for slug, concept_id in result.concept_ids.items()}
    assert [slug_by_id[concept_id] for concept_id in path] == [
        "composite-functions",
        "power-rule-derivatives",
        "chain-rule",
    ]


def test_approved_path_for_target_without_prerequisites_is_the_target_only(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")
    result = load_calculus_pack(conn, user_id=user, data_root=data_root)
    function_notation = result.concept_ids["function-notation"]
    # Reject the edges into function-notation so the target has no approved prerequisite.
    conn.execute(
        "UPDATE prerequisite_edges SET review_status = 'rejected' WHERE to_concept_id = ? AND course_id = ?",
        (function_notation, result.course_id),
    )
    conn.commit()

    path = approved_path(
        conn,
        user_id=user,
        course_id=result.course_id,
        version_id=result.version_id,
        target_concept_id=function_notation,
    )

    assert path == [function_notation]


def test_approved_path_for_target_without_item_is_empty(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")
    result = load_calculus_pack(conn, user_id=user, data_root=data_root)

    path = approved_path(
        conn,
        user_id=user,
        course_id=result.course_id,
        version_id=result.version_id,
        target_concept_id=result.concept_ids["functions"],
    )

    assert path == []


def test_approved_path_is_isolated_by_user_and_course(conn, data_root):
    user_a = create_user(conn, "a@example.com", "Student A", "hash")
    user_b = create_user(conn, "b@example.com", "Student B", "hash")
    result_a = load_calculus_pack(conn, user_id=user_a, data_root=data_root)
    result_b = load_calculus_pack(conn, user_id=user_b, data_root=data_root)

    leaked = approved_path(
        conn,
        user_id=user_b,
        course_id=result_a.course_id,
        version_id=result_a.version_id,
        target_concept_id=result_a.concept_ids["chain-rule"],
    )
    assert leaked == []

    for result in (result_a, result_b):
        assert _count(conn, "SELECT COUNT(*) FROM concepts WHERE course_id = ?", (result.course_id,)) == 25
    assert set(result_a.concept_ids.values()).isdisjoint(result_b.concept_ids.values())


def test_failing_embed_leaves_no_course_and_no_files(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")

    def failing_embed(texts):
        raise RuntimeError("embedding service down")

    with pytest.raises(RuntimeError, match="embedding service down"):
        load_calculus_pack(conn, user_id=user, data_root=data_root, embed_fn=failing_embed)

    assert list_courses(conn, user) == []
    assert _count(conn, "SELECT COUNT(*) FROM source_versions", ()) == 0
    assert [path for path in Path(data_root).rglob("*") if path.is_file()] == []


def test_loading_twice_creates_two_courses(conn, data_root):
    user = create_user(conn, "a@example.com", "Student A", "hash")

    first = load_calculus_pack(conn, user_id=user, data_root=data_root)
    second = load_calculus_pack(conn, user_id=user, data_root=data_root)

    assert first.course_id != second.course_id
    assert len(list_courses(conn, user)) == 2
    for result in (first, second):
        assert _count(conn, "SELECT COUNT(*) FROM concepts WHERE course_id = ?", (result.course_id,)) == 25
