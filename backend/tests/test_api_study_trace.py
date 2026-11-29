import secrets
import sqlite3
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# `uv run pytest` does not put the backend folder on sys.path, and the project is not installed.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api import deps
from app.db.repository import create_course, create_user
from app.db.session import connect
from app.llm.gemini_client import BUDGET_MESSAGE, UNAVAILABLE_MESSAGE, GeminiClient
from app.llm.prompts import ClaimModel, StudyAnswer
from app.main import app
from app.trace.gap_scheduler import REMEDIATED_AFTER, next_review_after
from seeds.calculus_i_content import CONCEPTS
from seeds.loader import SeedResult, load_calculus_pack

NAMES = {concept.slug: concept.name for concept in CONCEPTS}
PAGE_14_QUOTE = "d/dx [f(g(x))] = f'(g(x)) * g'(x)"
CLARIFY_MESSAGE = "I could not read that answer. Write it as a single expression in x, e.g. 6(3x+1)."


class ScriptedTransport:
    """Returns the same JSON text on every generate call, or raises the given error."""

    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.calls = 0

    def generate_json(self, *, model, system, prompt, schema):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.text, 10, 5

    def embed(self, *, model, texts, task_type):
        raise AssertionError("embeddings are off in these tests")


@dataclass
class World:
    seed: sqlite3.Connection
    harness: "Harness"
    client_a: TestClient
    client_b: TestClient
    pack_a: SeedResult
    pack_b: SeedResult
    user_a: str


@dataclass
class Harness:
    transport: ScriptedTransport
    budget_cap_idr: float


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "mindster.db"))
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "files"))
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setenv("DEMO_ACCOUNTS", "1")
    monkeypatch.delenv("TRACE_MODE", raising=False)

    harness = Harness(transport=ScriptedTransport(), budget_cap_idr=150000.0)

    def fake_llm(conn: deps.ConnDep) -> GeminiClient:
        return GeminiClient(conn, harness.transport, model_id="fake-model", budget_cap_idr=harness.budget_cap_idr)

    app.dependency_overrides[deps.get_optional_llm] = lambda: None
    app.dependency_overrides[deps.get_llm] = fake_llm

    seed = connect(str(tmp_path / "mindster.db"))
    data_root = str(tmp_path / "files")
    user_a = create_user(seed, "a@example.com", "Student A", "hash")
    pack_a = load_calculus_pack(seed, user_id=user_a, data_root=data_root)
    user_b = create_user(seed, "b@example.com", "Student B", "hash")
    pack_b = load_calculus_pack(seed, user_id=user_b, data_root=data_root)

    yield World(
        seed=seed,
        harness=harness,
        client_a=_signed_in_client(seed, user_a),
        client_b=_signed_in_client(seed, user_b),
        pack_a=pack_a,
        pack_b=pack_b,
        user_a=user_a,
    )

    app.dependency_overrides.clear()
    seed.close()


def _signed_in_client(conn: sqlite3.Connection, user_id: str) -> TestClient:
    # Sessions are created directly, so these tests do not depend on the login route.
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (id_hash, user_id, expires_at) VALUES (?, ?, datetime('now', '+1 day'))",
        (deps.hash_session_token(token), user_id),
    )
    conn.commit()
    client = TestClient(app)
    client.cookies.set(deps.SESSION_COOKIE, token)
    return client


def _answer_json(passage_id: str, quote: str) -> str:
    claim = ClaimModel(statement="The chain rule multiplies the outer and inner derivatives.", passage_id=passage_id, verbatim_quote=quote)
    return StudyAnswer(status="supported", answer_markdown="Use the chain rule.", claims=[claim]).model_dump_json()


def _passage_with(conn: sqlite3.Connection, course_id: str, page: int, phrase: str) -> str:
    rows = conn.execute(
        "SELECT id, normalized_latex_text FROM passages WHERE course_id = ? AND page_number = ?",
        (course_id, page),
    ).fetchall()
    return next(row["id"] for row in rows if phrase in row["normalized_latex_text"])


def _key() -> str:
    return "k_" + secrets.token_hex(8)


def _start(client: TestClient, course_id: str, problem_id: str, root_answer: str):
    return client.post(
        f"/api/courses/{course_id}/trace/start", json={"problem_id": problem_id, "root_answer": root_answer}
    )


def _step(client: TestClient, course_id: str, trace_id: str, answer: str, key: str):
    return client.post(
        f"/api/courses/{course_id}/trace/{trace_id}/step", json={"answer": answer, "idempotency_key": key}
    )


def _run_trace(client: TestClient, course_id: str, problem_id: str, root_answer: str, answers: list[str]) -> dict:
    started = _start(client, course_id, problem_id, root_answer)
    assert started.status_code == 201, started.text
    view = started.json()["trace"]
    for answer in answers:
        response = _step(client, course_id, view["trace_id"], answer, _key())
        assert response.status_code == 200, response.text
        view = response.json()
    return view


def _chain_gap_trace(world: World) -> dict:
    # Composite and power checks pass, then the chain-rule check matches the concept misconception.
    course_id = world.pack_a.course_id
    return _run_trace(
        world.client_a,
        course_id,
        world.pack_a.problem_ids["chain-rule-root"],
        "2(3x+1)",
        ["3x+1", "3", "2(3x+1)"],
    )


def _save_gap(world: World, trace_id: str) -> dict:
    response = world.client_a.post(f"/api/courses/{world.pack_a.course_id}/gaps", json={"trace_id": trace_id})
    assert response.status_code == 201, response.text
    return response.json()


def _count(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    return conn.execute(sql, params).fetchone()[0]


# --- Study ---


def test_cited_quote_on_page_14_is_supported_and_jumps_to_page_14(world):
    course_id = world.pack_a.course_id
    passage_id = _passage_with(world.seed, course_id, 14, PAGE_14_QUOTE)
    world.harness.transport = ScriptedTransport(text=_answer_json(passage_id, PAGE_14_QUOTE))

    response = world.client_a.post(
        f"/api/courses/{course_id}/study/ask", json={"question": "how do I differentiate (3x+1)^2"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "supported"
    assert body["page_jump"] == 14
    assert len(body["claims"]) == 1
    assert body["claims"][0]["passage_id"] == passage_id
    assert body["claims"][0]["quote"] == PAGE_14_QUOTE
    assert body["claims"][0]["page_number"] == 14


def test_citation_of_an_unknown_passage_is_insufficient_evidence(world):
    course_id = world.pack_a.course_id
    world.harness.transport = ScriptedTransport(text=_answer_json("p_fake", PAGE_14_QUOTE))

    response = world.client_a.post(
        f"/api/courses/{course_id}/study/ask", json={"question": "chain rule with a fake citation"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "insufficient_evidence"
    assert body["claims"] == []
    assert body["dropped_count"] == 1


def test_question_with_no_matching_passage_skips_the_model(world):
    course_id = world.pack_a.course_id

    response = world.client_a.post(f"/api/courses/{course_id}/study/ask", json={"question": "zzqqxx"})

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "insufficient_evidence"
    assert world.harness.transport.calls == 0


def test_model_outage_returns_503_with_the_fixed_message(world):
    course_id = world.pack_a.course_id
    world.harness.transport = ScriptedTransport(error=ConnectionError("network down"))

    response = world.client_a.post(f"/api/courses/{course_id}/study/ask", json={"question": "chain rule outage check"})

    assert response.status_code == 503
    assert response.json()["detail"] == UNAVAILABLE_MESSAGE


def test_spent_budget_returns_429(world):
    course_id = world.pack_a.course_id
    passage_id = _passage_with(world.seed, course_id, 14, PAGE_14_QUOTE)
    world.harness.transport = ScriptedTransport(text=_answer_json(passage_id, PAGE_14_QUOTE))
    world.harness.budget_cap_idr = 0.0

    response = world.client_a.post(f"/api/courses/{course_id}/study/ask", json={"question": "chain rule budget check"})

    assert response.status_code == 429
    assert response.json()["detail"] == BUDGET_MESSAGE
    assert world.harness.transport.calls == 0


def test_course_without_ready_sources_returns_409(world):
    empty_course = create_course(world.seed, world.user_a, "Empty", "EMPTY")

    response = world.client_a.post(f"/api/courses/{empty_course}/study/ask", json={"question": "chain rule"})

    assert response.status_code == 409
    assert response.json()["detail"] == "This course has no ready sources yet."


def test_problems_list_contains_the_root_problem(world):
    course_id = world.pack_a.course_id

    response = world.client_a.get(f"/api/courses/{course_id}/problems")

    assert response.status_code == 200, response.text
    root = next(item for item in response.json() if item["id"] == world.pack_a.problem_ids["chain-rule-root"])
    assert root["is_practice"] is False


# --- Trace ---


def test_wrong_root_answer_walks_three_checks_to_a_chain_rule_gap(world):
    course_id = world.pack_a.course_id
    root_id = world.pack_a.problem_ids["chain-rule-root"]

    started = _start(world.client_a, course_id, root_id, "2(3x+1)")
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["outcome"] == "trace"
    trace = body["trace"]
    assert trace["total_steps"] == 3
    assert trace["current_check"]["concept_name"] == NAMES["composite-functions"]
    trace_id = trace["trace_id"]

    after_first = _step(world.client_a, course_id, trace_id, "3x+1", _key()).json()
    assert after_first["current_check"]["concept_name"] == NAMES["power-rule-derivatives"]

    after_second = _step(world.client_a, course_id, trace_id, "3", _key()).json()
    assert after_second["current_check"]["concept_name"] == NAMES["chain-rule"]

    final = _step(world.client_a, course_id, trace_id, "2(3x+1)", _key()).json()
    assert final["status"] == "stopped_gap_found"
    assert final["outcome"] == "candidate_gap"
    assert final["current_check"] is None
    assert final["gap"]["concept_name"] == NAMES["chain-rule"]
    assert final["gap"]["evidence"]["page_number"] == 14
    assert NAMES["chain-rule"] in final["note"]
    assert "cn_" not in final["note"]
    assert "(2x - 1)^3" in final["practice_problem"]["prompt_text"]


def test_correct_root_answer_creates_no_trace(world):
    course_id = world.pack_a.course_id

    response = _start(world.client_a, course_id, world.pack_a.problem_ids["chain-rule-root"], "18x+6")

    assert response.status_code == 200, response.text
    assert response.json() == {"outcome": "correct", "trace": None}
    assert _count(world.seed, "SELECT COUNT(*) FROM trace_sessions") == 0


def test_root_answer_with_an_unknown_variable_asks_for_clarification(world):
    course_id = world.pack_a.course_id

    response = _start(world.client_a, course_id, world.pack_a.problem_ids["chain-rule-root"], "6(3y+1)")

    assert response.status_code == 200, response.text
    assert response.json() == {"outcome": "clarify", "message": CLARIFY_MESSAGE, "trace": None}
    assert _count(world.seed, "SELECT COUNT(*) FROM trace_sessions") == 0


def test_wrong_answer_on_a_concept_without_checks_stops_with_insufficient_evidence(world):
    course_id = world.pack_a.course_id
    # "Limits" has no diagnostic item, so no reviewed path can check it.
    world.seed.execute(
        "INSERT INTO problems (id, source_version_id, course_id, user_id, target_concept_id, prompt_text, "
        "reference_sympy_expr, variables_json, misconception_rules_json, is_practice) "
        "SELECT 'pb_no_checks', source_version_id, course_id, user_id, ?, 'Find the limit of 2x as x goes to 1.', "
        "'2', '[\"x\"]', '[]', 0 FROM problems WHERE id = ?",
        (world.pack_a.concept_ids["limits"], world.pack_a.problem_ids["chain-rule-root"]),
    )
    world.seed.commit()

    started = _start(world.client_a, course_id, "pb_no_checks", "5")

    assert started.status_code == 201, started.text
    trace = started.json()["trace"]
    assert trace["status"] == "stopped_slip_or_unclear"
    assert trace["outcome"] == "insufficient_evidence"
    assert trace["total_steps"] == 0
    assert trace["current_check"] is None


def test_second_wrong_start_returns_the_active_trace(world):
    course_id = world.pack_a.course_id
    root_id = world.pack_a.problem_ids["chain-rule-root"]

    first = _start(world.client_a, course_id, root_id, "2(3x+1)")
    second = _start(world.client_a, course_id, root_id, "2(3x+1)")

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["trace"]["trace_id"] == first.json()["trace"]["trace_id"]
    assert _count(world.seed, "SELECT COUNT(*) FROM trace_sessions") == 1


def test_replayed_step_returns_the_same_view_and_writes_no_second_attempt(world):
    course_id = world.pack_a.course_id
    started = _start(world.client_a, course_id, world.pack_a.problem_ids["chain-rule-root"], "2(3x+1)")
    trace_id = started.json()["trace"]["trace_id"]
    key = _key()

    first = _step(world.client_a, course_id, trace_id, "3x+1", key)
    replay = _step(world.client_a, course_id, trace_id, "3x+1", key)

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert _count(world.seed, "SELECT COUNT(*) FROM attempts WHERE trace_session_id = ?", (trace_id,)) == 1


def test_unclear_step_asks_for_clarification_and_does_not_advance(world):
    course_id = world.pack_a.course_id
    started = _start(world.client_a, course_id, world.pack_a.problem_ids["chain-rule-root"], "2(3x+1)")
    trace_id = started.json()["trace"]["trace_id"]

    unclear = _step(world.client_a, course_id, trace_id, "?", _key()).json()

    assert unclear["step_index"] == 0
    assert unclear["attempt_no"] == 2
    assert unclear["current_check"]["is_clarification"] is True
    assert unclear["current_check"]["concept_name"] == NAMES["composite-functions"]
    status = world.seed.execute(
        "SELECT grade_status FROM attempts WHERE trace_session_id = ?", (trace_id,)
    ).fetchone()[0]
    assert status == "clarification_requested"

    answered = _step(world.client_a, course_id, trace_id, "3x+1", _key()).json()
    assert answered["step_index"] == 1
    assert answered["current_check"]["is_clarification"] is False


# --- Gaps ---


def test_saved_gap_is_idempotent_listed_and_due_only_when_its_date_passes(world):
    course_id = world.pack_a.course_id
    trace = _chain_gap_trace(world)
    url = f"/api/courses/{course_id}/gaps"

    created = world.client_a.post(url, json={"trace_id": trace["trace_id"]})
    again = world.client_a.post(url, json={"trace_id": trace["trace_id"]})

    assert created.status_code == 201, created.text
    assert again.status_code == 200, again.text
    gap_id = created.json()["id"]
    assert again.json()["id"] == gap_id
    assert created.json()["status"] == "tentative"
    assert created.json()["concept_name"] == NAMES["chain-rule"]
    assert created.json()["evidence_page"] == 14

    listed = world.client_a.get(url).json()
    assert [gap["id"] for gap in listed] == [gap_id]
    assert world.client_a.get(f"/api/courses/{course_id}/review-queue").json() == []

    world.seed.execute("UPDATE gaps SET next_review_at = '2000-01-01 00:00:00' WHERE id = ?", (gap_id,))
    world.seed.commit()
    due = world.client_a.get(f"/api/courses/{course_id}/review-queue").json()
    assert [gap["id"] for gap in due] == [gap_id]


def test_three_practice_passes_remediate_the_gap(world):
    course_id = world.pack_a.course_id
    gap = _save_gap(world, _chain_gap_trace(world)["trace_id"])
    url = f"/api/gaps/{gap['id']}"

    after_two = None
    for _ in range(REMEDIATED_AFTER - 1):
        after_two = world.client_a.patch(url, json={"action": "practice_pass"}).json()
    assert after_two["status"] == "tentative"
    assert after_two["remediation_pass_count"] == REMEDIATED_AFTER - 1

    final = world.client_a.patch(url, json={"action": "practice_pass"})
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "remediated"
    assert final.json()["remediation_pass_count"] == REMEDIATED_AFTER
    assert world.client_a.get(f"/api/courses/{course_id}/gaps").json()[0]["status"] == "remediated"


def test_rejected_gap_cannot_be_practised(world):
    course_id = world.pack_a.course_id
    composite = _run_trace(
        world.client_a,
        course_id,
        world.pack_a.problem_ids["chain-rule-root"],
        "2(3x+1)",
        ["(3x+1)^2"],
    )
    assert composite["outcome"] == "candidate_gap"
    assert composite["gap"]["concept_name"] == NAMES["composite-functions"]
    gap = _save_gap(world, composite["trace_id"])

    rejected = world.client_a.patch(f"/api/gaps/{gap['id']}", json={"action": "reject"})
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected_by_student"

    practised = world.client_a.patch(f"/api/gaps/{gap['id']}", json={"action": "practice_pass"})
    assert practised.status_code == 409


def test_careless_slip_trace_cannot_be_saved_as_a_gap(world):
    course_id = world.pack_a.course_id
    slip = _run_trace(
        world.client_a,
        course_id,
        world.pack_a.problem_ids["chain-rule-root"],
        "6(3x-1)",
        ["3x+1", "3", "6(3x-1)"],
    )
    assert slip["outcome"] == "careless_slip"

    response = world.client_a.post(f"/api/courses/{course_id}/gaps", json={"trace_id": slip["trace_id"]})

    assert response.status_code == 409
    assert response.json()["detail"] == "Only a suggested gap can be saved."


# --- Isolation and switches ---


def test_user_b_cannot_reach_user_a_traces_gaps_or_study(world):
    course_a = world.pack_a.course_id
    course_b = world.pack_b.course_id
    gap = _save_gap(world, _chain_gap_trace(world)["trace_id"])
    trace_id = world.seed.execute("SELECT id FROM trace_sessions WHERE user_id = ?", (world.user_a,)).fetchone()[0]

    assert world.client_b.get(f"/api/courses/{course_a}/trace/{trace_id}").status_code == 404
    # B's own course with A's trace id: the trace belongs to A, so B still gets 404.
    assert world.client_b.get(f"/api/courses/{course_b}/trace/{trace_id}").status_code == 404
    assert _step(world.client_b, course_a, trace_id, "3", _key()).status_code == 404
    assert _step(world.client_b, course_b, trace_id, "3", _key()).status_code == 404
    assert world.client_b.patch(f"/api/gaps/{gap['id']}", json={"action": "confirm"}).status_code == 404
    assert world.client_b.post(f"/api/courses/{course_a}/study/ask", json={"question": "chain rule"}).status_code == 404
    assert world.client_b.get(f"/api/courses/{course_a}/review-queue").status_code == 404
    assert world.client_b.post(f"/api/courses/{course_b}/gaps", json={"trace_id": trace_id}).status_code == 404


def test_trace_routes_are_off_when_trace_mode_is_off(world, monkeypatch):
    monkeypatch.setenv("TRACE_MODE", "off")
    course_id = world.pack_a.course_id

    response = _start(world.client_a, course_id, world.pack_a.problem_ids["chain-rule-root"], "2(3x+1)")

    assert response.status_code == 404
    assert _count(world.seed, "SELECT COUNT(*) FROM trace_sessions") == 0


# --- Scheduler ---


NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def test_saved_gap_is_due_tomorrow_with_no_passes():
    assert next_review_after("saved", 2, NOW) == (NOW + timedelta(days=1), 0)


def test_first_practice_pass_waits_three_days():
    assert next_review_after("practice_pass", 0, NOW) == (NOW + timedelta(days=3), 1)


def test_later_practice_passes_wait_a_week():
    assert next_review_after("practice_pass", 1, NOW) == (NOW + timedelta(days=7), 2)
    assert next_review_after("practice_pass", 2, NOW) == (NOW + timedelta(days=7), 3)


def test_practice_fail_resets_the_pass_count_and_is_due_tomorrow():
    assert next_review_after("practice_fail", 2, NOW) == (NOW + timedelta(days=1), 0)


def test_remediation_needs_three_passes():
    assert REMEDIATED_AFTER == 3


def test_conflict_note_shows_page_numbers_not_passage_ids(world):
    # Seen live: the model names passages by id in conflict_note.
    course_id = world.pack_a.course_id
    quote_13 = "log(x) and ln(x) both mean the natural logarithm"
    quote_20 = "writes log(x) for the base-10 logarithm"
    id_13 = _passage_with(world.seed, course_id, 13, quote_13)
    id_20 = _passage_with(world.seed, course_id, 20, quote_20)
    world.harness.transport = ScriptedTransport(
        text=StudyAnswer(
            status="conflicting_sources",
            answer_markdown="The notes disagree on log(x).",
            claims=[
                ClaimModel(statement="log is natural", passage_id=id_13, verbatim_quote=quote_13),
                ClaimModel(statement="log is base 10", passage_id=id_20, verbatim_quote=quote_20),
            ],
            conflict_note=f"Passage {id_13} says base e, whereas passage {id_20} says base 10.",
        ).model_dump_json()
    )

    response = world.client_a.post(
        f"/api/courses/{course_id}/study/ask", json={"question": "log natural logarithm base-10"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "conflicting_sources"
    assert body["conflict_note"] == "Passage page 13 says base e, whereas passage page 20 says base 10."
