"""Shared FastAPI dependencies: settings, DB connection, current user, owned course, LLM client.

Every course-scoped route depends on `owned_course`, which returns 404 (never 403) when the
course does not exist or belongs to someone else, so ids cannot be probed.
"""

import hashlib
import os
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Path

from app.db import repository
from app.db.session import connect
from app.llm.gemini_client import GeminiClient, from_env

SESSION_COOKIE = "mindster_session"


@dataclass(frozen=True)
class Settings:
    db_path: str
    data_root: str
    demo_accounts: bool
    trace_mode: bool
    cookie_secure: bool


def get_settings() -> Settings:
    return Settings(
        db_path=os.environ.get("DB_PATH", "data/mindster.db"),
        data_root=os.environ.get("DATA_ROOT", "data/files"),
        demo_accounts=os.environ.get("DEMO_ACCOUNTS") == "1",
        trace_mode=os.environ.get("TRACE_MODE", "on") != "off",
        cookie_secure=os.environ.get("COOKIE_SECURE", "1") == "1",
    )


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_conn(settings: SettingsDep) -> Iterator[sqlite3.Connection]:
    conn = connect(settings.db_path, check_same_thread=False)
    try:
        yield conn
    finally:
        conn.close()


ConnDep = Annotated[sqlite3.Connection, Depends(get_conn)]


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(conn: ConnDep, mindster_session: Annotated[str | None, Cookie()] = None) -> sqlite3.Row:
    if not mindster_session:
        raise HTTPException(status_code=401, detail="Please sign in.")
    user = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.id_hash = ? AND s.expires_at > datetime('now')",
        (hash_session_token(mindster_session),),
    ).fetchone()
    if user is None:
        raise HTTPException(status_code=401, detail="Your session has expired. Please sign in again.")
    return user


UserDep = Annotated[sqlite3.Row, Depends(current_user)]


def owned_course(conn: ConnDep, user: UserDep, course_id: Annotated[str, Path()]) -> sqlite3.Row:
    course = repository.get_course(conn, user["id"], course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found.")
    return course


CourseDep = Annotated[sqlite3.Row, Depends(owned_course)]


def get_llm(conn: ConnDep) -> GeminiClient:
    # Tests override this dependency with a client on a fake transport.
    try:
        return from_env(conn)
    except RuntimeError as exc:
        # Missing server configuration (e.g. no API key): the student can't fix it, so say so plainly.
        raise HTTPException(
            status_code=503, detail="The AI service is not configured on this server yet."
        ) from exc


LlmDep = Annotated[GeminiClient, Depends(get_llm)]


def get_optional_llm(conn: ConnDep) -> GeminiClient | None:
    # For steps that can degrade without the model (embeddings at upload, query embedding):
    # missing configuration means "lexical only", not an error. Tests override this too.
    try:
        return from_env(conn)
    except RuntimeError:
        return None


OptionalLlmDep = Annotated[GeminiClient | None, Depends(get_optional_llm)]
