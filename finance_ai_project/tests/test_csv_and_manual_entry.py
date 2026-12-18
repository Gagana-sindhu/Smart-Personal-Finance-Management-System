"""Comprehensive tests for CSV column alias handling, validation, and manual entry."""

from __future__ import annotations

import sqlite3
import pandas as pd
import pytest

from backend.database import init_db
from backend.services.auth_service import register_user
from backend.services.csv_import import (
    CsvParseError,
    clean_amount,
    clean_direction,
    normalize_columns,
    read_csv_bytes,
)
from backend.services.finance_analytics import compute_period_metrics
from backend.services.transaction_service import (
    get_user_transactions,
    import_csv_transactions,
    insert_manual_transaction,
)


@pytest.fixture
def temp_db():
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    user_id = register_user(conn, "testuser_csv", "password123")
    yield conn, user_id
    conn.close()


def test_csv_canonical_and_aliased_columns():
    """Verify flexible column aliasing correctly maps varied CSV headers."""
    # Canonical headers
    canonical_df = pd.DataFrame(
        [{"date": "2026-08-01", "details": "Store", "type": "debit", "amount": 100}]
    )
    norm = normalize_columns(canonical_df)
    assert set(norm.columns) >= {"date", "details", "type", "amount"}

    # Aliased headers
    aliased_df = pd.DataFrame(
        [
            {
                "Transaction Date": "2026-08-01",
                "Narration": "Swiggy Bangalore",
                "Dr/Cr": "DR",
                "Txn Amount": "₹450.00",
                "UTR": "UPI12345678",
                "Expense Category": "Food",
            }
        ]
    )
    norm_alias = normalize_columns(aliased_df)
    assert "date" in norm_alias.columns
    assert "details" in norm_alias.columns
    assert "type" in norm_alias.columns
    assert "amount" in norm_alias.columns
    assert "reference" in norm_alias.columns
    assert "category" in norm_alias.columns


def test_csv_missing_columns_helpful_error():
    """Missing required columns must produce descriptive errors referencing accepted aliases."""
    broken_df = pd.DataFrame([{"only_col": "some data"}])
    with pytest.raises(ValueError, match=r"missing required columns"):
        normalize_columns(broken_df)


def test_csv_amount_and_direction_cleaning():
    """Verify robust cleaning of amount strings and direction aliases."""
    assert clean_amount("₹1,250.75") == 1250.75
    assert clean_amount("$99.00") == 99.00
    assert clean_amount(500) == 500.0
    assert clean_amount(-250.5) == 250.5

    assert clean_direction("DR") == "debit"
    assert clean_direction("debit") == "debit"
    assert clean_direction("Withdrawal") == "debit"
    assert clean_direction("CR") == "credit"
    assert clean_direction("Credit") == "credit"
    assert clean_direction("Received") == "credit"


def test_csv_empty_file_error():
    """Empty CSV files must be cleanly rejected with CsvParseError."""
    with pytest.raises(CsvParseError, match="empty"):
        read_csv_bytes(b"")

    with pytest.raises(CsvParseError, match="empty"):
        read_csv_bytes(b"   \n  \n")


def test_csv_duplicate_prevention_end_to_end(temp_db):
    """Importing the same statement twice must detect duplicates and prevent double-counting."""
    conn, user_id = temp_db

    csv_data = (
        "date,details,type,amount,reference\n"
        "2026-08-10,Swiggy,debit,350,UPI999001\n"
        "2026-08-11,Apollo Pharmacy,debit,750,UPI999002\n"
        "2026-08-12,Salary Credit,credit,50000,UPI999003\n"
    ).encode("utf-8")

    # 1st import
    res1 = import_csv_transactions(conn, user_id, csv_data, filename="sample.csv")
    assert res1["imported"] == 3
    assert res1["duplicate"] == 0
    assert res1["invalid"] == 0

    # 2nd import of the identical statement
    res2 = import_csv_transactions(conn, user_id, csv_data, filename="sample.csv")
    assert res2["imported"] == 0
    assert res2["duplicate"] == 3
    assert res2["invalid"] == 0

    # Verify database total count
    df = get_user_transactions(conn, user_id)
    assert len(df) == 3


def test_manual_entry_validation_and_persistence(temp_db):
    """Verify manual transaction entry validation and persistence."""
    conn, user_id = temp_db

    # Valid manual debit
    manual_id = insert_manual_transaction(
        conn,
        user_id=user_id,
        txn_date="2026-09-18",
        merchant="Corner Coffee House",
        amount=280.0,
        direction="debit",
        category="Food",
        notes="Cash payment at local cafe",
    )
    assert manual_id > 0

    # Verify transaction is in user's history
    df = get_user_transactions(conn, user_id)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["merchant"] == "Corner Coffee House"
    assert row["amount"] == 280.0
    assert row["category"] == "Food"
    assert row["source_provider"] == "manual"

    # Verify manual transaction is properly aggregated in analytics
    metrics = compute_period_metrics(df, period="all")
    assert metrics["consumption_debit"] == 280.0
    assert metrics["total_debit"] == 280.0

    # Test invalid manual entries
    with pytest.raises(ValueError, match="Amount must be positive"):
        insert_manual_transaction(
            conn,
            user_id=user_id,
            txn_date="2026-09-18",
            merchant="Negative Store",
            amount=-50.0,
            direction="debit",
        )

    with pytest.raises(ValueError, match="Merchant name cannot be empty"):
        insert_manual_transaction(
            conn,
            user_id=user_id,
            txn_date="2026-09-18",
            merchant="   ",
            amount=50.0,
            direction="debit",
        )
