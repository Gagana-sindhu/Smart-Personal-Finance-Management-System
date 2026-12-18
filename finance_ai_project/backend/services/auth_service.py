from __future__ import annotations

import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

from backend.database import execute, fetch_one
from config.settings import settings


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def register_user(conn: sqlite3.Connection, username: str, password: str) -> int:
    username = (username or "").strip()
    password = password or ""
    if len(username) < 3:
        raise AuthError("Username must be at least 3 characters")
    if len(password) < 6:
        raise AuthError("Password must be at least 6 characters")
    existing = fetch_one(
        conn, "SELECT id FROM users WHERE username = ? COLLATE NOCASE", (username,)
    )
    if existing:
        raise AuthError("Username already exists", 409)
    pwd_hash = generate_password_hash(password)
    cur = execute(
        conn,
        "INSERT INTO users (username, password_hash) VALUES (?, ?)",
        (username, pwd_hash),
    )
    user_id = int(cur.lastrowid)
    execute(
        conn,
        "INSERT INTO user_budgets (user_id) VALUES (?)",
        (user_id,),
    )
    return user_id


def login_user(conn: sqlite3.Connection, username: str, password: str) -> tuple[int, str]:
    row = fetch_one(
        conn,
        "SELECT id, password_hash FROM users WHERE username = ? COLLATE NOCASE",
        ((username or "").strip(),),
    )
    if row is None or not check_password_hash(row["password_hash"], password or ""):
        raise AuthError("Invalid username or password", 401)
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    execute(
        conn,
        "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
        (token, row["id"], expires.isoformat()),
    )
    return int(row["id"]), token


def logout_user(conn: sqlite3.Connection, token: str) -> None:
    execute(conn, "DELETE FROM sessions WHERE token = ?", (token,))


def resolve_user(conn: sqlite3.Connection, token: str | None) -> int:
    if not token:
        raise AuthError("Authentication required", 401)
    row = fetch_one(
        conn,
        """
        SELECT s.user_id, s.expires_at FROM sessions s
        WHERE s.token = ?
        """,
        (token,),
    )
    if row is None:
        raise AuthError("Invalid or expired session", 401)
    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        execute(conn, "DELETE FROM sessions WHERE token = ?", (token,))
        raise AuthError("Session expired", 401)
    return int(row["user_id"])
