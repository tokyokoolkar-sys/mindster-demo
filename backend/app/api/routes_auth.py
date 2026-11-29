"""Account routes: register, log in and out, the current user, and the demo accounts."""

import hashlib
import hmac
import secrets
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.api.deps import SESSION_COOKIE, ConnDep, Settings, SettingsDep, UserDep, hash_session_token
from app.db import repository
from seeds.loader import load_calculus_pack
from seeds.outline import has_outline, seed_outline

router = APIRouter()

SESSION_LIFETIME_SECONDS = 7 * 24 * 60 * 60
DEMO_NAMES = {"a": "Demo Account A", "b": "Demo Account B"}
BAD_LOGIN_MESSAGE = "Email or password is incorrect."
DUPLICATE_EMAIL_MESSAGE = "An account with this email already exists."

# Stored as "scrypt$<salt hex>$<hash hex>". The parameters are fixed, so the string does not carry them.
SCRYPT_SALT_BYTES = 16
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254)]
LoginEmail = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254)]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class RegisterBody(BaseModel):
    email: Email
    password: str = Field(min_length=8, max_length=128)
    display_name: DisplayName

    @field_validator("email")
    @classmethod
    def email_contains_at(cls, value: str) -> str:
        if "@" not in value:
            raise ValueError("Enter an email address that contains @.")
        return value


class LoginBody(BaseModel):
    # No length or @ rule here: a malformed email gets the same 401 as a wrong password.
    email: LoginEmail
    password: str = Field(min_length=1, max_length=128)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    # A stored value that is not in scrypt format (such as the demo accounts' unusable hash) never matches.
    parts = stored.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN
    )
    return hmac.compare_digest(digest, expected)


# Checked against when the email is unknown, so an unknown email takes about as long as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _user_by_email(conn: sqlite3.Connection, email: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def _public_user(user: sqlite3.Row) -> dict[str, str]:
    return {"id": user["id"], "email": user["email"], "display_name": user["display_name"]}


def _start_session(conn: sqlite3.Connection, settings: Settings, response: Response, user_id: str) -> None:
    token = secrets.token_urlsafe(32)
    # Only the hash is stored, so a copy of the database cannot be replayed as a cookie.
    with conn:
        conn.execute(
            "INSERT INTO sessions (id_hash, user_id, expires_at) VALUES (?, ?, datetime('now', '+7 days'))",
            (hash_session_token(token), user_id),
        )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/register", status_code=201)
def register(body: RegisterBody, conn: ConnDep) -> dict[str, str]:
    try:
        user_id = repository.create_user(conn, body.email, body.display_name, hash_password(body.password))
    except sqlite3.IntegrityError as error:
        # The unique email constraint also catches two registrations racing each other.
        raise HTTPException(status_code=409, detail=DUPLICATE_EMAIL_MESSAGE) from error
    return {"id": user_id, "email": body.email, "display_name": body.display_name}


@router.post("/login")
def login(body: LoginBody, response: Response, conn: ConnDep, settings: SettingsDep) -> dict[str, str]:
    user = _user_by_email(conn, body.email)
    stored_hash = user["password_hash"] if user is not None else _DUMMY_HASH
    password_ok = verify_password(body.password, stored_hash)
    if user is None or not password_ok:
        raise HTTPException(status_code=401, detail=BAD_LOGIN_MESSAGE)
    _start_session(conn, settings, response, user["id"])
    return _public_user(user)


@router.post("/logout", status_code=204)
def logout(
    conn: ConnDep,
    settings: SettingsDep,
    mindster_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> Response:
    # The token itself is the scope here: it can only delete the session it names.
    if mindster_session:
        with conn:
            conn.execute("DELETE FROM sessions WHERE id_hash = ?", (hash_session_token(mindster_session),))
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure
    )
    return response


@router.get("/me")
def me(user: UserDep) -> dict[str, str]:
    return _public_user(user)


@router.post("/demo/{which}")
def demo_login(which: str, response: Response, conn: ConnDep, settings: SettingsDep) -> dict[str, str]:
    if not settings.demo_accounts:
        raise HTTPException(status_code=404)
    display_name = DEMO_NAMES.get(which)
    if display_name is None:
        raise HTTPException(status_code=404)

    user = _demo_user(conn, which, display_name)
    has_course = conn.execute("SELECT 1 FROM courses WHERE user_id = ? LIMIT 1", (user["id"],)).fetchone()
    if has_course is None:
        load_calculus_pack(conn, user_id=user["id"], data_root=settings.data_root)
    first = conn.execute("SELECT id FROM courses WHERE user_id = ? ORDER BY created_at LIMIT 1", (user["id"],)).fetchone()
    if first is not None and not has_outline(conn, user_id=user["id"], course_id=first["id"]):
        seed_outline(conn, user_id=user["id"], course_id=first["id"])
    _start_session(conn, settings, response, user["id"])
    return _public_user(user)


def _demo_user(conn: sqlite3.Connection, which: str, display_name: str) -> sqlite3.Row:
    email = f"demo-{which}@mindster.local"
    user = _user_by_email(conn, email)
    if user is None:
        # The password is not in scrypt format, so no login can ever match it.
        unusable_hash = "!" + secrets.token_urlsafe(32)
        try:
            repository.create_user(conn, email, display_name, unusable_hash)
        except sqlite3.IntegrityError:
            # Another request created the demo account first; the lookup below returns its row.
            pass
        user = _user_by_email(conn, email)
    if user is None:
        raise RuntimeError(f"demo account {email!r} is missing after create")
    return user
