from __future__ import annotations

import io
import sqlite3
from pathlib import Path

import pytest

from backend.database import get_connection
from backend.services.transaction_service import (
    compute_transaction_fingerprint,
    import_parsed_transactions,
)
from parsers.normalize import ParseResult, ParsedTransaction

ROOT = Path(__file__).resolve().parent.parent


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_gpay_double_import_end_to_end(client):
    """Verify that importing the same Google Pay PDF statement twice inserts zero duplicates."""
    # 1. Register and authenticate user
    client.post(
        "/api/auth/register",
        json={"username": "gpay_tester", "password": "password123"},
    )
    r_login = client.post(
        "/api/auth/login",
        json={"username": "gpay_tester", "password": "password123"},
    )
    token = r_login.get_json()["token"]

    pdf_path = ROOT / "backend" / "gpay_statement.pdf"
    assert pdf_path.is_file(), f"Sample statement not found at {pdf_path}"
    pdf_bytes = pdf_path.read_bytes()

    # 2. First Import
    r_imp1 = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(pdf_bytes), "gpay_statement.pdf"), "provider": "google_pay"},
        content_type="multipart/form-data",
    )
    assert r_imp1.status_code == 200
    res1 = r_imp1.get_json()

    assert res1["extracted"] == 274
    assert res1["imported"] == 274
    assert res1["inserted"] == 274
    assert res1["duplicate"] == 0
    assert res1["duplicates_skipped"] == 0
    assert res1["invalid"] == 0
    assert res1["status"] == "completed"
    assert "Completed" in res1["status_label"]

    # 3. Second Import of the exact same PDF
    r_imp2 = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(pdf_bytes), "gpay_statement.pdf"), "provider": "google_pay"},
        content_type="multipart/form-data",
    )
    assert r_imp2.status_code == 200
    res2 = r_imp2.get_json()

    # Verify that the second import inserts ZERO duplicate records and skips all 274
    assert res2["extracted"] == 274
    assert res2["imported"] == 0
    assert res2["inserted"] == 0
    assert res2["duplicate"] == 274
    assert res2["duplicates_skipped"] == 274
    assert res2["invalid"] == 0
    assert res2["status"] == "all_duplicates"
    assert "Skipped" in res2["status_label"]

    # 4. Verify Database Record Count directly
    r_txns = client.get("/api/transactions/", headers=_auth_headers(token))
    txns = r_txns.get_json()["transactions"]
    assert len(txns) == 274, f"Expected exactly 274 transactions, but database contains {len(txns)}"


def test_gpay_statement_missing_upi_duplicate_prevention(client):
    """Verify stable fingerprinting prevents duplicates even when UPI reference IDs are missing."""
    client.post(
        "/api/auth/register",
        json={"username": "no_upi_user", "password": "password123"},
    )
    r_login = client.post(
        "/api/auth/login",
        json={"username": "no_upi_user", "password": "password123"},
    )
    token = r_login.get_json()["token"]

    with get_connection() as conn:
        user_row = conn.execute("SELECT id FROM users WHERE username = 'no_upi_user'").fetchone()
        user_id = user_row["id"]

        # 3 transactions: two identical charges on the same day to test occurrence indexing + one different charge
        txns = [
            ParsedTransaction(
                txn_date="2026-08-10",
                txn_time="09:15 AM",
                merchant="Chai Point",
                amount=25.0,
                direction="debit",
                upi_reference=None,  # Missing UPI ID
            ),
            ParsedTransaction(
                txn_date="2026-08-10",
                txn_time="09:15 AM",
                merchant="Chai Point",
                amount=25.0,
                direction="debit",
                upi_reference=None,  # Same amount, same date, same time, missing UPI ID
            ),
            ParsedTransaction(
                txn_date="2026-08-10",
                txn_time="01:30 PM",
                merchant="Fresh Lunch",
                amount=150.0,
                direction="debit",
                upi_reference=None,  # Missing UPI ID
            ),
        ]
        parsed = ParseResult(provider="google_pay", transactions=txns)

        # First import: all 3 should be inserted
        res1 = import_parsed_transactions(conn, user_id, parsed, "pdf", "test_no_upi.pdf")
        assert res1["extracted"] == 3
        assert res1["inserted"] == 3
        assert res1["imported"] == 3
        assert res1["duplicate"] == 0

        # Second import: exact same batch should result in 0 inserted, 3 duplicate skipped
        res2 = import_parsed_transactions(conn, user_id, parsed, "pdf", "test_no_upi.pdf")
        assert res2["extracted"] == 3
        assert res2["inserted"] == 0
        assert res2["imported"] == 0
        assert res2["duplicate"] == 3
        assert res2["duplicates_skipped"] == 3
        assert res2["status"] == "all_duplicates"

        # Check total database count
        count = conn.execute(
            "SELECT COUNT(*) as cnt FROM transactions WHERE user_id = ?", (user_id,)
        ).fetchone()["cnt"]
        assert count == 3


def test_database_level_fingerprint_unique_constraint(app):
    """Verify that SQLite engine strictly rejects duplicate fingerprints at the database level."""
    with get_connection() as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('db_constraint_user', 'hash')")
        user_row = conn.execute("SELECT id FROM users WHERE username = 'db_constraint_user'").fetchone()
        user_id = user_row["id"]

        fp = "fp:google_pay:unique_test_fingerprint_123"

        # First insert succeeds
        conn.execute(
            """
            INSERT INTO transactions
            (user_id, txn_date, merchant, amount, direction, category, fingerprint)
            VALUES (?, '2026-09-01', 'Test Merchant', 100.0, 'debit', 'Food', ?)
            """,
            (user_id, fp),
        )

        # Second insert with identical user_id and fingerprint must raise IntegrityError
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO transactions
                (user_id, txn_date, merchant, amount, direction, category, fingerprint)
                VALUES (?, '2026-09-01', 'Test Merchant', 100.0, 'debit', 'Food', ?)
                """,
                (user_id, fp),
            )

        # Transactions with NULL fingerprint (e.g. manual entries) can coexist without conflict
        conn.execute(
            """
            INSERT INTO transactions
            (user_id, txn_date, merchant, amount, direction, category, fingerprint)
            VALUES (?, '2026-09-01', 'Cash Expense 1', 50.0, 'debit', 'Food', NULL)
            """,
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO transactions
            (user_id, txn_date, merchant, amount, direction, category, fingerprint)
            VALUES (?, '2026-09-01', 'Cash Expense 2', 50.0, 'debit', 'Food', NULL)
            """,
            (user_id,),
        )


def test_import_result_summary_contract(client):
    """Verify all 5 required summary fields are present in import response."""
    client.post(
        "/api/auth/register",
        json={"username": "summary_user", "password": "password123"},
    )
    r_login = client.post(
        "/api/auth/login",
        json={"username": "summary_user", "password": "password123"},
    )
    token = r_login.get_json()["token"]

    pdf_path = ROOT / "backend" / "gpay_statement.pdf"
    r_imp = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(pdf_path.read_bytes()), "gpay_statement.pdf"), "provider": "google_pay"},
        content_type="multipart/form-data",
    )
    assert r_imp.status_code == 200
    res = r_imp.get_json()

    # All 5 fields required by user prompt
    assert "extracted" in res  # Transactions extracted from the PDF
    assert "inserted" in res   # New transactions inserted
    assert "duplicate" in res  # Duplicate transactions skipped
    assert "invalid" in res    # Invalid transactions rejected
    assert "status" in res     # Final import status
    assert "status_label" in res
