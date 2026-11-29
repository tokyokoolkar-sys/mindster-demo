import hashlib
import random
from pathlib import Path

import pymupdf
import pytest
import tiktoken

from app.db.repository import (
    create_course,
    create_user,
    get_passage,
    search_fts,
    search_vec,
)
from app.db.session import connect
from app.ingestion.chunker import CHUNK_TOKENS, OVERLAP_TOKENS, chunk_pages
from app.ingestion.ingest import ingest_upload
from app.ingestion.pdf_pipeline import (
    MAX_FILE_BYTES,
    PageText,
    UploadRejected,
    detect_formula_flags,
    render_page_png,
    validate_upload,
)


def make_pdf(page_texts: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    return doc.tobytes()


CLEAN_PAGES = [
    "Limits describe how a function behaves near a point.",
    "The derivative measures the instantaneous rate of change.",
    "Integration accumulates the area under a curve.",
]


@pytest.fixture
def conn(tmp_path):
    # A file database, not :memory:, so WAL is exercised.
    connection = connect(str(tmp_path / "mindster.db"))
    yield connection
    connection.close()


@pytest.fixture
def data_root(tmp_path):
    return str(tmp_path / "data")


@pytest.fixture
def owner(conn):
    user_id = create_user(conn, "student@example.com", "Student", "hash")
    course_id = create_course(conn, user_id, "Calculus I", "MATH101")
    return user_id, course_id


def scalar(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def count_files(data_root: str) -> int:
    root = Path(data_root)
    return sum(1 for path in root.rglob("*") if path.is_file()) if root.exists() else 0


def test_clean_three_page_pdf_ingests_and_activates(conn, owner, data_root):
    user_id, course_id = owner
    data = make_pdf(CLEAN_PAGES)

    result = ingest_upload(
        conn, user_id=user_id, course_id=course_id, files=[("notes.pdf", data)], data_root=data_root
    )

    assert result.total_pages == 3
    assert result.flagged_passage_ids == []
    status = scalar(conn, "SELECT status FROM source_versions WHERE id = ?", (result.version_id,))
    assert status == "ready"
    active = scalar(conn, "SELECT active_source_version_id FROM courses WHERE id = ?", (course_id,))
    assert active == result.version_id

    pages = sorted(
        row["page_number"]
        for row in conn.execute("SELECT page_number FROM passages WHERE source_version_id = ?", (result.version_id,))
    )
    assert pages == [1, 2, 3]

    sha = hashlib.sha256(data).hexdigest()
    expected_path = Path(data_root) / user_id / course_id / f"{sha}.pdf"
    assert expected_path.read_bytes() == data
    stored = scalar(conn, "SELECT storage_path FROM source_files WHERE source_version_id = ?", (result.version_id,))
    assert stored == str(expected_path)

    hits = search_fts(conn, user_id, course_id, result.version_id, "derivative")
    hit_passage = get_passage(conn, user_id, course_id, hits[0][0])
    assert hit_passage["page_number"] == 2


def test_page_with_replacement_glyph_is_flagged_and_not_activated(conn, owner, data_root, monkeypatch):
    user_id, course_id = owner
    # insert_text cannot write U+FFFD into the base-14 font (it comes back as U+00B7), so the
    # page is made to extract the replacement char to exercise the flagging path.
    original_get_text = pymupdf.Page.get_text

    def broken_glyph_get_text(self, *args, **kwargs):
        return original_get_text(self, *args, **kwargs).replace("·", "�")

    monkeypatch.setattr(pymupdf.Page, "get_text", broken_glyph_get_text)
    pages = [
        "Limits describe how a function behaves near a point.",
        "Area · under the curve is the integral of the function.",
        "Integration accumulates the area under a curve.",
    ]
    data = make_pdf(pages)

    result = ingest_upload(
        conn, user_id=user_id, course_id=course_id, files=[("notes.pdf", data)], data_root=data_root
    )

    assert result.flagged_passage_ids
    for passage_id in result.flagged_passage_ids:
        assert get_passage(conn, user_id, course_id, passage_id)["page_number"] == 2
    flagged_rows = conn.execute(
        "SELECT page_number, has_unreadable_formula, formula_review_status FROM passages WHERE source_version_id = ?",
        (result.version_id,),
    ).fetchall()
    for row in flagged_rows:
        expected = row["page_number"] == 2
        assert bool(row["has_unreadable_formula"]) == expected
        assert row["formula_review_status"] == ("flagged" if expected else "ok")
    status = scalar(conn, "SELECT status FROM source_versions WHERE id = ?", (result.version_id,))
    assert status == "needs_formula_review"
    assert scalar(conn, "SELECT active_source_version_id FROM courses WHERE id = ?", (course_id,)) is None


def test_detect_formula_flags_each_heuristic():
    assert detect_formula_flags("bad � glyph") == ("replacement_glyph",)
    assert detect_formula_flags("numerator\n----\ndenominator") == ("orphan_fraction_bar",)
    assert detect_formula_flags("f(x = 2") == ("unbalanced_brackets",)
    assert detect_formula_flags("[a, b) and {c}") == ("unbalanced_brackets",)
    assert detect_formula_flags("x  y") == ("private_use_glyph",)
    assert detect_formula_flags("f'(x) = 2x + 3") == ()


def test_validate_upload_rejects_zero_files():
    with pytest.raises(UploadRejected, match="at least one PDF"):
        validate_upload([])


def test_validate_upload_rejects_more_than_three_files():
    files = [(f"part{i}.pdf", make_pdf(CLEAN_PAGES)) for i in range(4)]
    with pytest.raises(UploadRejected, match="4 files"):
        validate_upload(files)


def test_validate_upload_rejects_non_pdf_bytes():
    with pytest.raises(UploadRejected, match="not a PDF"):
        validate_upload([("notes.pdf", b"just some text, not a pdf")])


def test_validate_upload_rejects_oversized_file():
    with pytest.raises(UploadRejected, match="limit is 20 MB"):
        validate_upload([("big.pdf", b"%PDF-" + b"0" * MAX_FILE_BYTES)])


def test_validate_upload_rejects_more_than_sixty_pages():
    files = [
        ("first.pdf", make_pdf(CLEAN_PAGES * 10 + [CLEAN_PAGES[0]])),  # 31 pages
        ("second.pdf", make_pdf(CLEAN_PAGES * 10)),  # 30 pages
    ]
    with pytest.raises(UploadRejected, match="61 pages"):
        validate_upload(files)


def test_validate_upload_rejects_scanned_looking_pdf():
    scanned = make_pdf([CLEAN_PAGES[0], CLEAN_PAGES[1], "", "", ""])
    with pytest.raises(UploadRejected, match="looks scanned"):
        validate_upload([("scan.pdf", scanned)])


def test_validate_upload_rejects_password_protected_pdf():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), CLEAN_PAGES[0], fontsize=11)
    locked = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    with pytest.raises(UploadRejected, match="password-protected"):
        validate_upload([("locked.pdf", locked)])


def test_validate_upload_accepts_clean_pdf():
    validate_upload([("notes.pdf", make_pdf(CLEAN_PAGES))])


def test_chunk_pages_windows_overlap_and_stay_on_their_page():
    encoding = tiktoken.get_encoding("cl100k_base")
    # Only words that are a single token with a leading space, so token boundaries fall on word
    # boundaries. The seeded random choice keeps the token stream from repeating with a short period.
    candidates = [
        "the", "limit", "function", "derivative", "slope", "curve", "area", "rate", "point", "value",
        "graph", "series", "integral", "domain", "range", "tangent", "vector", "matrix", "theorem", "proof",
    ]
    single = [word for word in candidates if len(encoding.encode(" " + word)) == 1]
    assert len(single) == len(candidates)
    rng = random.Random(7)
    long_text = " ".join(rng.choice(single) for _ in range(1000))
    short_text = "A short page about limits."
    pages = [
        PageText(page_number=1, text=long_text, formula_flags=()),
        PageText(page_number=2, text=short_text, formula_flags=()),
    ]
    full_ids = encoding.encode(long_text, disallowed_special=())
    assert len(full_ids) > 2 * CHUNK_TOKENS

    starts = []
    start = 0
    while True:
        starts.append(start)
        if start + CHUNK_TOKENS >= len(full_ids):
            break
        start += CHUNK_TOKENS - OVERLAP_TOKENS
    expected_windows = [full_ids[s : s + CHUNK_TOKENS] for s in starts]

    chunks = chunk_pages(pages)
    first_page = [chunk for chunk in chunks if chunk.page_number == 1]
    second_page = [chunk for chunk in chunks if chunk.page_number == 2]

    assert [chunk.chunk_index for chunk in first_page] == list(range(len(first_page)))
    assert [chunk.chunk_index for chunk in second_page] == [0]
    assert [encoding.encode(chunk.text, disallowed_special=()) for chunk in first_page] == expected_windows
    assert [chunk.token_count for chunk in first_page] == [len(window) for window in expected_windows]
    assert all(chunk.token_count <= CHUNK_TOKENS for chunk in first_page)
    assert len(expected_windows[-1]) > OVERLAP_TOKENS
    assert expected_windows[-1][-1] == full_ids[-1]
    for left, right in zip(first_page, first_page[1:]):
        left_ids = encoding.encode(left.text, disallowed_special=())
        right_ids = encoding.encode(right.text, disallowed_special=())
        assert left_ids[-OVERLAP_TOKENS:] == right_ids[:OVERLAP_TOKENS]
    assert second_page[0].text == short_text
    assert second_page[0].token_count == len(encoding.encode(short_text))


def test_embed_fn_vectors_are_stored_and_searchable(conn, owner, data_root):
    user_id, course_id = owner

    def fake_embed(texts):
        return [[0.0] * 767 + [1.0]] * len(texts)

    result = ingest_upload(
        conn,
        user_id=user_id,
        course_id=course_id,
        files=[("notes.pdf", make_pdf(CLEAN_PAGES))],
        data_root=data_root,
        embed_fn=fake_embed,
    )

    hits = search_vec(conn, user_id, course_id, result.version_id, [0.0] * 767 + [1.0], k=10)
    assert {passage_id for passage_id, _ in hits} == set(result.passage_ids)


def test_embed_fn_wrong_count_rolls_back_everything(conn, owner, data_root):
    user_id, course_id = owner
    calls = []

    def bad_embed(texts):
        calls.append(len(texts))
        if len(calls) == 1:
            return [[0.0] * 767 + [1.0]] * len(texts)
        return [[0.0] * 767 + [1.0]] * (len(texts) - 1)

    files = [("first.pdf", make_pdf(CLEAN_PAGES)), ("second.pdf", make_pdf(CLEAN_PAGES))]
    with pytest.raises(ValueError, match="vectors"):
        ingest_upload(
            conn, user_id=user_id, course_id=course_id, files=files, data_root=data_root, embed_fn=bad_embed
        )

    assert len(calls) == 2
    assert scalar(conn, "SELECT COUNT(*) FROM source_versions WHERE course_id = ?", (course_id,)) == 0
    assert scalar(conn, "SELECT COUNT(*) FROM passages WHERE course_id = ?", (course_id,)) == 0
    assert scalar(conn, "SELECT COUNT(*) FROM passages_fts WHERE course_id = ?", (course_id,)) == 0
    assert scalar(conn, "SELECT COUNT(*) FROM passages_vec WHERE course_id = ?", (course_id,)) == 0
    assert count_files(data_root) == 0


def test_ingest_into_another_users_course_raises_and_writes_nothing(conn, owner, data_root):
    _, course_id = owner
    intruder_id = create_user(conn, "other@example.com", "Other", "hash")

    with pytest.raises(LookupError):
        ingest_upload(
            conn,
            user_id=intruder_id,
            course_id=course_id,
            files=[("notes.pdf", make_pdf(CLEAN_PAGES))],
            data_root=data_root,
        )

    assert count_files(data_root) == 0
    assert scalar(conn, "SELECT COUNT(*) FROM source_versions WHERE course_id = ?", (course_id,)) == 0


def test_render_page_png_returns_png_bytes():
    png = render_page_png(make_pdf(CLEAN_PAGES), page_number=2)
    assert png.startswith(b"\x89PNG")
