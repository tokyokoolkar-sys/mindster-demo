import sqlite3
from pathlib import Path

import sqlite_vec

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(db_path: str, *, check_same_thread: bool = True) -> sqlite3.Connection:
    # FastAPI may run a dependency and its endpoint on different worker threads; each request
    # still uses its connection from one thread at a time.
    conn = sqlite3.connect(db_path, check_same_thread=check_same_thread)
    # Extension loading stays on only for sqlite_vec.load; nothing else may load code.
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)

    # WAL needs a real file; an in-memory database reports 'memory' and ignores it.
    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row

    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return conn
