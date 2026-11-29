"""Demo outline for the Calculus I pack: chapters by page range, and example materials from the LMS,
the student and other sources. Every material opens a page of the pack's one real PDF, so the sidebar
works end to end; the rows are marked is_demo so the UI can say so."""

import sqlite3

from app.db import repository

# number, title, first page, last page (None: a chapter with no slides yet)
CHAPTERS: list[tuple[int, str, int | None, int | None]] = [
    (1, "Algebra foundations", 1, 3),
    (2, "Functions", 4, 6),
    (3, "Limits and continuity", 7, 7),
    (4, "Derivative rules", 8, 10),
    (5, "Chain rule and beyond", 11, 15),
    (6, "Applications", 16, 18),
    (7, "Integrals", None, None),
]

# chapter (None: Sources), title, kind, origin, synced, is_new, page
MATERIALS: list[tuple[int | None, str, str, str, bool, bool, int]] = [
    (1, "Ch 1 study pack", "pack", "mine", False, False, 1),
    (1, "Lecture 1: Algebra review", "slides", "lms", True, False, 1),
    (1, "Exponent rules cheat sheet", "doc", "mine", False, False, 2),
    (2, "Lecture 2: Functions", "slides", "lms", True, False, 4),
    (2, "Lecture 3: Inverse functions", "slides", "lms", True, True, 6),
    (2, "Seniors' summary, functions", "doc", "other", False, False, 4),
    (3, "Lecture 4: Limits", "slides", "lms", True, False, 7),
    (3, "Limits, my notes", "doc", "mine", False, False, 7),
    (4, "Lecture 5: Derivative rules", "slides", "lms", True, False, 8),
    (4, "Lecture 6: Product and quotient", "slides", "lms", True, True, 9),
    (4, "Past exam 2025, derivatives", "doc", "other", False, False, 8),
    (5, "Lecture 7: Chain rule", "slides", "lms", True, False, 14),
    (5, "Chain rule, my notes", "doc", "mine", False, False, 14),
    (5, "Lecture 8: Implicit differentiation", "slides", "lms", True, True, 15),
    (6, "Lecture 9: Related rates", "slides", "lms", True, False, 16),
    (6, "Lecture 10: Curve sketching", "slides", "lms", True, False, 18),
    (None, "Assignment 1: Derivatives", "assignment", "lms", True, False, 8),
]


def has_outline(conn: sqlite3.Connection, *, user_id: str, course_id: str) -> bool:
    row = conn.execute("SELECT 1 FROM course_chapters WHERE course_id = ? AND user_id = ? LIMIT 1", (course_id, user_id)).fetchone()
    return row is not None


def seed_outline(conn: sqlite3.Connection, *, user_id: str, course_id: str) -> None:
    chapter_ids: dict[int, str] = {}
    for number, title, page_from, page_to in CHAPTERS:
        chapter_ids[number] = repository.new_id("ch")
        conn.execute(
            "INSERT INTO course_chapters (id, course_id, user_id, number, title, page_from, page_to) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (chapter_ids[number], course_id, user_id, number, title, page_from, page_to),
        )
    for sort, (chapter, title, kind, origin, synced, is_new, page) in enumerate(MATERIALS):
        conn.execute(
            "INSERT INTO course_materials (id, course_id, user_id, chapter_id, title, kind, origin, synced, is_new, page_from, is_demo, sort) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (repository.new_id("mt"), course_id, user_id, chapter_ids.get(chapter) if chapter else None,
             title, kind, origin, int(synced), int(is_new), page, sort),
        )
    conn.commit()
