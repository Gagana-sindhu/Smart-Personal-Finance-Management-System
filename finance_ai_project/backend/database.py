"""SQLite persistence layer."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, Iterable

from config.settings import settings

SCHEMA_VERSION = 1


def _connect() -> sqlite3.Connection:
    path = settings.database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _apply_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                txn_date TEXT NOT NULL,
                merchant TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount >= 0),
                direction TEXT NOT NULL CHECK(direction IN ('debit','credit')),
                category TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'completed',
                upi_reference TEXT,
                source_provider TEXT,
                source_import_id INTEGER,
                notes TEXT,
                fingerprint TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_txn_user_date ON transactions(user_id, txn_date);
            DROP INDEX IF EXISTS idx_txn_upi_unique;
            CREATE UNIQUE INDEX IF NOT EXISTS idx_txn_upi_unique
                ON transactions(user_id, upi_reference, source_provider)
                WHERE upi_reference IS NOT NULL AND upi_reference != '';

            CREATE TABLE IF NOT EXISTS category_corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                merchant_pattern TEXT NOT NULL,
                category TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(user_id, merchant_pattern)
            );

            CREATE TABLE IF NOT EXISTS import_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                source_type TEXT NOT NULL,
                filename TEXT,
                provider TEXT,
                imported_count INTEGER NOT NULL DEFAULT 0,
                skipped_count INTEGER NOT NULL DEFAULT 0,
                invalid_count INTEGER NOT NULL DEFAULT 0,
                duplicate_count INTEGER NOT NULL DEFAULT 0,
                warnings TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS user_budgets (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                monthly_income REAL NOT NULL DEFAULT 0,
                monthly_budget REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS category_budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                category TEXT NOT NULL,
                allocated_amount REAL NOT NULL CHECK(allocated_amount >= 0),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(user_id, category)
            );
            """
        )
    # Ensure fingerprint column exists for legacy databases
    cols = [r[1] for r in conn.execute("PRAGMA table_info(transactions)").fetchall()]
    if "fingerprint" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN fingerprint TEXT")

    # Backfill fingerprints for rows that have UPI references or legacy notes
    conn.execute(
        """
        UPDATE transactions
        SET fingerprint = 'upi:' || LOWER(COALESCE(source_provider, 'unknown')) || ':' || TRIM(upi_reference)
        WHERE (fingerprint IS NULL OR fingerprint = '') AND upi_reference IS NOT NULL AND upi_reference != ''
        """
    )
    conn.execute(
        """
        UPDATE transactions
        SET fingerprint = notes
        WHERE (fingerprint IS NULL OR fingerprint = '') AND notes LIKE 'fp:%'
        """
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_txn_fingerprint_unique
            ON transactions(user_id, fingerprint)
            WHERE fingerprint IS NOT NULL AND fingerprint != ''
        """
    )

    ih_cols = [r[1] for r in conn.execute("PRAGMA table_info(import_history)").fetchall()]
    if "original_import_id" not in ih_cols:
        conn.execute("ALTER TABLE import_history ADD COLUMN original_import_id INTEGER")
    if "statement_start_date" not in ih_cols:
        conn.execute("ALTER TABLE import_history ADD COLUMN statement_start_date TEXT")
    if "statement_end_date" not in ih_cols:
        conn.execute("ALTER TABLE import_history ADD COLUMN statement_end_date TEXT")

    row = conn.execute(
        "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO schema_migrations (version) VALUES (?)",
            (SCHEMA_VERSION,),
        )


def init_db(conn: sqlite3.Connection | None = None) -> None:
    """Initialize database tables and schema migrations."""
    if conn is not None:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        _apply_schema(conn)
        conn.commit()
    else:
        with get_connection() as c:
            _apply_schema(c)


def execute(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
    return conn.execute(sql, tuple(params))


def fetch_one(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
    return execute(conn, sql, params).fetchone()


def fetch_all(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
    return execute(conn, sql, params).fetchall()
