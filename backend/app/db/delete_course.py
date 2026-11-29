import shutil
import sqlite3
from pathlib import Path


def delete_course(conn: sqlite3.Connection, user_id: str, course_id: str, data_root: str) -> bool:
    # Resolve and check the folder before touching the database, so a bad id fails
    # before anything is deleted.
    root = Path(data_root).resolve()
    folder = (root / user_id / course_id).resolve()
    if not folder.is_relative_to(root) or len(folder.relative_to(root).parts) != 2:
        raise ValueError(f"course folder {str(folder)!r} is not data_root/user/course under {str(root)!r}")

    with conn:
        deleted = conn.execute(
            "DELETE FROM courses WHERE id = ? AND user_id = ?",
            (course_id, user_id),
        ).rowcount
        if deleted == 0:
            return False
        # Cascades and the passages_ad trigger clean most rows; FTS and vec tables are
        # virtual, so their rows are removed explicitly as well.
        conn.execute("DELETE FROM passages_fts WHERE course_id = ?", (course_id,))
        conn.execute("DELETE FROM passages_vec WHERE course_id = ?", (course_id,))

    if folder.exists():
        shutil.rmtree(folder)
    return True
