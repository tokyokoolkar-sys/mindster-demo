import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.llm.gemini_client import GeminiClient
from app.main import app

PASSWORD = "correct horse battery"
LONG_TEXT = "Lecture notes on limits and continuity. This page has enough selectable words to pass the scan check."


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "m.db"))
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "files"))
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setenv("DEMO_ACCOUNTS", "1")
    app.dependency_overrides[deps.get_optional_llm] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_pdf(page_texts: list[str]) -> bytes:
    doc = pymupdf.open()
    try:
        for text in page_texts:
            doc.new_page().insert_text((72, 72), text, fontsize=11)
        return doc.tobytes()
    finally:
        doc.close()


def register_and_login(client: TestClient, email: str) -> dict:
    registered = client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "display_name": "Student"}
    )
    assert registered.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200
    return login.json()


def create_course(client: TestClient, title: str = "Calculus I") -> str:
    response = client.post("/api/courses", json={"title": title, "code": "MATH101"})
    assert response.status_code == 201
    return response.json()["id"]


def upload_pdfs(client: TestClient, course_id: str, pdfs: list[tuple[str, bytes]]):
    files = [("files", (name, data, "application/pdf")) for name, data in pdfs]
    return client.post(f"/api/courses/{course_id}/versions/upload", files=files)


def demo_course(client: TestClient, which: str) -> str:
    assert client.post(f"/api/auth/demo/{which}").status_code == 200
    courses = client.get("/api/courses").json()
    assert len(courses) == 1
    return courses[0]["id"]


def test_register_then_login_then_me_returns_the_account(client):
    registered = client.post(
        "/api/auth/register",
        json={"email": "  Student@Example.com ", "password": PASSWORD, "display_name": "Student"},
    )
    assert registered.status_code == 201
    assert registered.json()["email"] == "student@example.com"

    login = client.post("/api/auth/login", json={"email": "student@example.com", "password": PASSWORD})
    assert login.status_code == 200
    assert login.json() == {"id": registered.json()["id"], "email": "student@example.com", "display_name": "Student"}

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == login.json()


def test_register_does_not_log_in(client):
    client.post("/api/auth/register", json={"email": "a@example.com", "password": PASSWORD, "display_name": "A"})

    assert client.get("/api/auth/me").status_code == 401


def test_login_with_wrong_password_returns_401_with_the_generic_message(client):
    register_and_login(client, "a@example.com")
    client.post("/api/auth/logout")

    response = client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong password"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Email or password is incorrect."


def test_login_with_unknown_email_returns_the_same_401(client):
    response = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": PASSWORD})

    assert response.status_code == 401
    assert response.json()["detail"] == "Email or password is incorrect."


def test_register_with_existing_email_returns_409(client):
    register_and_login(client, "a@example.com")

    response = client.post(
        "/api/auth/register", json={"email": "A@example.com", "password": PASSWORD, "display_name": "Other"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "An account with this email already exists."


def test_me_without_a_cookie_returns_401(client):
    assert client.get("/api/auth/me").status_code == 401


def test_logout_ends_the_session(client):
    register_and_login(client, "a@example.com")

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_login_cookie_is_httponly_lax_and_rooted(client):
    register_and_login(client, "a@example.com")

    login = client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})

    set_cookie = login.headers["set-cookie"].lower()
    assert "mindster_session=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "path=/" in set_cookie


def test_course_create_list_get_and_delete(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)

    listed = client.get("/api/courses").json()
    assert [course["id"] for course in listed] == [course_id]

    course = client.get(f"/api/courses/{course_id}")
    assert course.status_code == 200
    assert course.json()["title"] == "Calculus I"
    assert course.json()["versions"] == []
    assert course.json()["files"] == []

    assert client.delete(f"/api/courses/{course_id}").status_code == 204
    assert client.get(f"/api/courses/{course_id}").status_code == 404
    assert client.get("/api/courses").json() == []


def test_deleting_a_course_removes_its_files_folder(client, tmp_path):
    me = register_and_login(client, "a@example.com")
    course_id = create_course(client)
    assert upload_pdfs(client, course_id, [("notes.pdf", make_pdf([LONG_TEXT]))]).status_code == 201
    folder = tmp_path / "files" / me["id"] / course_id
    assert folder.is_dir()

    assert client.delete(f"/api/courses/{course_id}").status_code == 204

    assert not folder.exists()


def test_upload_two_page_pdf_makes_a_ready_active_version(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)

    response = upload_pdfs(client, course_id, [("notes.pdf", make_pdf([LONG_TEXT, LONG_TEXT]))])

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "ready"
    assert body["total_pages"] == 2
    assert body["flagged_passage_ids"] == []
    assert body["embeddings"] is False
    course = client.get(f"/api/courses/{course_id}").json()
    assert course["active_source_version_id"] == body["version_id"]
    assert course["files"][0]["filename"] == "notes.pdf"
    assert course["files"][0]["page_count"] == 2


def test_file_download_returns_pdf_bytes(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)
    version = upload_pdfs(client, course_id, [("notes.pdf", make_pdf([LONG_TEXT]))]).json()
    file_id = client.get(f"/api/courses/{course_id}").json()["files"][0]["id"]

    response = client.get(f"/api/courses/{course_id}/versions/{version['version_id']}/files/{file_id}")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")


def test_page_png_returns_an_image(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)
    version = upload_pdfs(client, course_id, [("notes.pdf", make_pdf([LONG_TEXT]))]).json()
    file_id = client.get(f"/api/courses/{course_id}").json()["files"][0]["id"]

    response = client.get(
        f"/api/courses/{course_id}/versions/{version['version_id']}/pages/1.png", params={"file_id": file_id}
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_upload_of_a_non_pdf_returns_422_with_a_readable_message(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)

    response = upload_pdfs(client, course_id, [("notes.txt", b"just some text")])

    assert response.status_code == 422
    assert "notes.txt is not a PDF file" in response.json()["detail"]


def test_upload_of_four_files_returns_422(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)
    pdf = make_pdf([LONG_TEXT])

    response = upload_pdfs(client, course_id, [(f"part{i}.pdf", pdf) for i in range(4)])

    assert response.status_code == 422
    assert "limit is 3" in response.json()["detail"]


def test_formula_flag_holds_the_version_until_the_passage_is_corrected(client):
    register_and_login(client, "a@example.com")
    course_id = create_course(client)
    # Base-14 fonts cannot write an em dash (it comes back as U+FFFD), so the fraction bar is ASCII hyphens.
    flagged_page = f"{LONG_TEXT}\n------\nnumerator over denominator"

    upload = upload_pdfs(client, course_id, [("notes.pdf", make_pdf([flagged_page]))])

    assert upload.status_code == 201
    version_id = upload.json()["version_id"]
    assert upload.json()["status"] == "needs_formula_review"
    assert len(upload.json()["flagged_passage_ids"]) == 1
    assert client.get(f"/api/courses/{course_id}").json()["active_source_version_id"] is None

    flagged = client.get(f"/api/courses/{course_id}/versions/{version_id}/passages", params={"flagged": "true"})
    assert flagged.status_code == 200
    passage_id = flagged.json()[0]["id"]

    corrected = client.patch(
        f"/api/courses/{course_id}/versions/{version_id}/passages/{passage_id}",
        json={"normalized_latex_text": f"{LONG_TEXT}\n\\frac{{numerator}}{{denominator}}"},
    )

    assert corrected.status_code == 200
    assert corrected.json()["formula_review_status"] == "corrected"
    assert corrected.json()["version_status"] == "ready"
    course = client.get(f"/api/courses/{course_id}").json()
    assert course["active_source_version_id"] == version_id


def test_embedding_failure_retries_lexically_and_reports_no_embeddings(client):
    class FailingTransport:
        def generate_json(self, **_kwargs):
            raise AssertionError("upload must not call the generation model")

        def embed(self, *, model, texts, task_type):
            raise RuntimeError("embedding service is down")

    def failing_llm(conn: deps.ConnDep) -> GeminiClient:
        return GeminiClient(conn, FailingTransport(), model_id="test-model")

    app.dependency_overrides[deps.get_optional_llm] = failing_llm
    register_and_login(client, "a@example.com")
    course_id = create_course(client)

    response = upload_pdfs(client, course_id, [("notes.pdf", make_pdf([LONG_TEXT]))])

    assert response.status_code == 201
    assert response.json()["embeddings"] is False
    assert response.json()["status"] == "ready"
    assert client.get(f"/api/courses/{course_id}").json()["active_source_version_id"] == response.json()["version_id"]


def test_another_user_gets_404_on_every_course_route(client):
    course_id = demo_course(client, "a")
    version_id = client.get(f"/api/courses/{course_id}").json()["active_source_version_id"]
    file_id = client.get(f"/api/courses/{course_id}").json()["files"][0]["id"]
    passage_id = client.get(
        f"/api/courses/{course_id}/versions/{version_id}/passages", params={"flagged": "false"}
    ).json()[0]["id"]
    edge_id = client.get(f"/api/courses/{course_id}/graph").json()["edges"][0]["id"]

    intruder = TestClient(app)
    register_and_login(intruder, "intruder@example.com")
    base = f"/api/courses/{course_id}"
    attempts = [
        intruder.get(base),
        intruder.delete(base),
        upload_pdfs(intruder, course_id, [("notes.pdf", make_pdf([LONG_TEXT]))]),
        intruder.get(f"{base}/versions/{version_id}/files/{file_id}"),
        intruder.get(f"{base}/versions/{version_id}/pages/1.png", params={"file_id": file_id}),
        intruder.get(f"{base}/versions/{version_id}/passages", params={"flagged": "false"}),
        intruder.patch(
            f"{base}/versions/{version_id}/passages/{passage_id}", json={"normalized_latex_text": "changed"}
        ),
        intruder.get(f"{base}/graph"),
        intruder.patch(
            f"{base}/versions/{version_id}/edges/{edge_id}", json={"review_status": "rejected"}
        ),
    ]

    assert [response.status_code for response in attempts] == [404] * len(attempts)


def test_another_users_attempts_leave_the_owners_data_unchanged(client, tmp_path):
    course_id = demo_course(client, "a")
    owner_id = client.get("/api/auth/me").json()["id"]
    base = f"/api/courses/{course_id}"
    before = client.get(base).json()
    version_id = before["active_source_version_id"]
    passage_before = client.get(
        f"{base}/versions/{version_id}/passages", params={"flagged": "false"}
    ).json()[0]
    edge_before = client.get(f"{base}/graph").json()["edges"][0]

    intruder = TestClient(app)
    register_and_login(intruder, "intruder@example.com")
    intruder.delete(base)
    upload_pdfs(intruder, course_id, [("notes.pdf", make_pdf([LONG_TEXT]))])
    intruder.patch(
        f"{base}/versions/{version_id}/passages/{passage_before['id']}",
        json={"normalized_latex_text": "changed"},
    )
    intruder.patch(f"{base}/versions/{version_id}/edges/{edge_before['id']}", json={"review_status": "rejected"})

    after = client.get(base).json()
    assert after["versions"] == before["versions"]
    assert after["active_source_version_id"] == version_id
    assert client.get(f"{base}/versions/{version_id}/passages", params={"flagged": "false"}).json()[0] == passage_before
    assert client.get(f"{base}/graph").json()["edges"][0] == edge_before
    assert (tmp_path / "files" / owner_id / course_id).is_dir()


def test_demo_login_gives_one_course_with_25_concepts_and_ordered_outline(client):
    assert client.post("/api/auth/demo/a").status_code == 200
    course_id = client.get("/api/courses").json()[0]["id"]

    graph = client.get(f"/api/courses/{course_id}/graph").json()

    assert len(graph["concepts"]) == 25
    names = [line.split(" (requires:")[0] for line in graph["outline"].split("\n")]
    # The seed writes these names in sentence case, so the match ignores case.
    lowered = [name.lower() for name in names]
    assert lowered.index("chain rule") > lowered.index("composite functions")


def test_demo_login_twice_keeps_one_course(client):
    assert client.post("/api/auth/demo/a").status_code == 200
    assert client.post("/api/auth/demo/a").status_code == 200

    assert len(client.get("/api/courses").json()) == 1


def test_demo_login_is_404_when_demo_accounts_are_off(client, monkeypatch):
    monkeypatch.delenv("DEMO_ACCOUNTS")

    assert client.post("/api/auth/demo/a").status_code == 404


def test_owner_can_approve_and_reject_an_edge(client):
    demo_course(client, "a")
    course_id = client.get("/api/courses").json()[0]["id"]
    version_id = client.get(f"/api/courses/{course_id}").json()["active_source_version_id"]
    edge_id = client.get(f"/api/courses/{course_id}/graph").json()["edges"][0]["id"]
    edge_path = f"/api/courses/{course_id}/versions/{version_id}/edges/{edge_id}"

    approved = client.patch(edge_path, json={"review_status": "approved"})
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "approved"

    rejected = client.patch(edge_path, json={"review_status": "rejected", "reviewer_note": "Not a real prerequisite"})
    assert rejected.status_code == 200
    assert rejected.json()["review_status"] == "rejected"
    assert rejected.json()["reviewer_note"] == "Not a real prerequisite"


def test_demo_outline_has_chapters_materials_and_one_waiting_chapter(client):
    course_id = demo_course(client, "a")
    assert client.post("/api/auth/demo/a").status_code == 200  # a second login does not seed twice
    out = client.get(f"/api/courses/{course_id}/outline").json()
    assert [c["number"] for c in out["chapters"]] == list(range(1, 8))
    assert out["chapters"][-1]["materials"] == []
    origins = {m["origin"] for c in out["chapters"] for m in c["materials"]}
    assert origins == {"lms", "mine", "other"}
    assert [m["kind"] for m in out["unfiled"]] == ["assignment"]


def test_outline_of_new_course_lists_no_chapters(client):
    register_and_login(client, "outline@x.id")
    cid = client.post("/api/courses", json={"title": "Calc II", "code": "M102"}).json()["id"]
    assert client.get(f"/api/courses/{cid}/outline").json() == {"chapters": [], "unfiled": []}
