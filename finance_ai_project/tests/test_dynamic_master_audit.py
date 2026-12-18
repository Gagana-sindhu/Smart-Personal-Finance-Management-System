"""Comprehensive Regression Test Suite for Dynamic Data, Provider Isolation,
Statement Period, CSV/PDF Pipeline, and No-Hardcoding Enforcement.

All 16 Scenarios run on isolated temporary databases via client fixture.
"""

from __future__ import annotations

import io
import re
import sqlite3
from pathlib import Path
import pandas as pd
import pytest

from backend.database import get_connection
from backend.services.csv_import import (
    clean_amount,
    clean_date,
    clean_direction,
    normalize_columns,
    preview_csv,
    read_csv_bytes,
)
from backend.services.finance_analytics import compute_period_metrics
from config.settings import settings

ROOT = Path(__file__).resolve().parent.parent


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _setup_user(client, username="dynamic_user"):
    client.post("/api/auth/register", json={"username": username, "password": "password123"})
    r_login = client.post("/api/auth/login", json={"username": username, "password": "password123"})
    token = r_login.get_json()["token"]
    return token


# ---------------------------------------------------------------------------
# Scenario 1: Google Pay Statement Upload (Dynamic Period & Metrics)
# ---------------------------------------------------------------------------
def test_scenario_01_gpay_upload_dynamic_metrics(client):
    token = _setup_user(client, "user_sc01")
    client.post(
        "/api/transactions/budget",
        headers=_auth_headers(token),
        json={"monthly_income": 45000.0, "monthly_budget": 12000.0},
    )

    # Ingest GPay-style transactions
    csv_content = (
        "Date,Description,Amount,Type\n"
        "2026-07-05,Supermarket Groceries,2500.00,Debit\n"
        "2026-07-12,Metro Travel,350.00,Debit\n"
        "2026-07-18,Friend Transfer,5000.00,Debit\n"
        "2026-07-25,Cashback Received,150.00,Credit\n"
    )
    # Tag transfer as Transfer
    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_content.encode("utf-8")), "gpay_july.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    res = r.get_json()
    assert res["inserted"] == 4
    import_id = res["import_id"]

    # Mark friend transfer as Personal Transfer
    txns = client.get(f"/api/transactions/?import_id={import_id}", headers=_auth_headers(token)).get_json()["transactions"]
    for t in txns:
        if "Friend Transfer" in t["merchant"]:
            client.patch(f"/api/transactions/{t['id']}", headers=_auth_headers(token), json={"category": "Personal Transfer"})

    # Check dashboard summary for this import
    s_resp = client.get(
        f"/api/transactions/summary?import_id={import_id}",
        headers=_auth_headers(token),
    )
    assert s_resp.status_code == 200
    summary = s_resp.get_json()
    assert summary["total_debit"] == 7850.00
    assert summary["total_credit"] == 150.00
    assert summary["consumption_debit"] == 2850.00  # 2500 + 350
    assert summary["personal_transfers"] == 5000.00
    assert summary["estimated_savings"] == 45000.0 - 2850.00
    assert summary["scoped_months"] == ["2026-07"]


# ---------------------------------------------------------------------------
# Scenario 2: PhonePe Statement Upload & Provider Switch Isolation
# ---------------------------------------------------------------------------
def test_scenario_02_phonepe_provider_switch_isolation(client):
    token = _setup_user(client, "user_sc02")
    # 1. Add GPay transactions
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-08-10", "merchant": "GPay Merchant", "amount": 1000.0, "source_provider": "google_pay"},
    )
    # 2. Add PhonePe transactions
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-08-15", "merchant": "PhonePe Fuel", "amount": 2000.0, "source_provider": "phonepe"},
    )

    # Query strictly PhonePe
    r_phonepe = client.get(
        "/api/transactions/summary?provider=phonepe",
        headers=_auth_headers(token),
    )
    s_phonepe = r_phonepe.get_json()
    assert s_phonepe["total_debit"] == 2000.0
    assert s_phonepe["consumption_debit"] == 2000.0

    # Query strictly Google Pay
    r_gpay = client.get(
        "/api/transactions/summary?provider=google_pay",
        headers=_auth_headers(token),
    )
    s_gpay = r_gpay.get_json()
    assert s_gpay["total_debit"] == 1000.0
    assert s_gpay["consumption_debit"] == 1000.0


# ---------------------------------------------------------------------------
# Scenario 3: CSV Statement Switch & Zero Leakage
# ---------------------------------------------------------------------------
def test_scenario_03_csv_statement_switch_zero_leakage(client):
    token = _setup_user(client, "user_sc03")
    # Manual Google Pay & PhonePe transactions
    client.post("/api/transactions/manual", headers=_auth_headers(token), json={"txn_date": "2026-05-01", "merchant": "GPay Shop", "amount": 500.0, "source_provider": "google_pay"})
    client.post("/api/transactions/manual", headers=_auth_headers(token), json={"txn_date": "2026-05-02", "merchant": "PhonePe Mart", "amount": 750.0, "source_provider": "phonepe"})

    # Import CSV
    csv_data = "txn_date,details,type,amount\n2026-05-10,CSV Book Store,debit,1200.00\n"
    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_data.encode("utf-8")), "bank.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200

    # Scope to CSV only
    summary_csv = client.get("/api/transactions/summary?provider=csv", headers=_auth_headers(token)).get_json()
    assert summary_csv["total_debit"] == 1200.0
    assert summary_csv["consumption_debit"] == 1200.0

    # Whole DB should have 500 + 750 + 1200 = 2450
    summary_all = client.get("/api/transactions/summary?provider=all", headers=_auth_headers(token)).get_json()
    assert summary_all["total_debit"] == 2450.0


# ---------------------------------------------------------------------------
# Scenario 4: Multi-Month CSV Statement
# ---------------------------------------------------------------------------
def test_scenario_04_multi_month_csv_statement(client):
    token = _setup_user(client, "user_sc04")
    csv_data = (
        "Date,Narration,Amount,Type\n"
        "2026-01-15,January Rent,10000.00,Debit\n"
        "2026-02-15,February Rent,10000.00,Debit\n"
        "2026-03-15,March Rent,10000.00,Debit\n"
    )
    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_data.encode("utf-8")), "quarter1.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200

    overview = client.get("/api/transactions/summary?period=all", headers=_auth_headers(token)).get_json()
    assert overview["available_months"] == ["2026-01", "2026-02", "2026-03"]
    assert overview["month_count"] == 3
    assert overview["total_debit"] == 30000.0


# ---------------------------------------------------------------------------
# Scenario 5: 1-Month CSV Statement Provisional Baseline Forecast
# ---------------------------------------------------------------------------
def test_scenario_05_one_month_csv_provisional_baseline(client):
    token = _setup_user(client, "user_sc05")
    csv_data = (
        "Date,Description,Amount,Type\n"
        "2026-04-05,Groceries,3200.00,Debit\n"
        "2026-04-12,Electricity,1800.00,Debit\n"
    )
    r_imp = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_data.encode("utf-8")), "april.csv")},
        content_type="multipart/form-data",
    )
    import_id = r_imp.get_json()["import_id"]

    pred_resp = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"income": 50000.0, "budget": 15000.0, "import_id": import_id},
    )
    assert pred_resp.status_code == 200
    pred = pred_resp.get_json()
    assert pred["is_provisional"] is True
    assert pred["distinct_months_available"] == 1
    assert pred["predicted_expense"] == 5000.00  # 3200 + 1800
    assert pred["reference_month"] == "2026-04"
    assert pred["predicted_for_month"] == "2026-05"


# ---------------------------------------------------------------------------
# Scenario 6: Duplicate Re-import Prevention
# ---------------------------------------------------------------------------
def test_scenario_06_duplicate_reimport_prevention(client):
    token = _setup_user(client, "user_sc06")
    csv_bytes = (
        "Date,Description,Amount,Type\n"
        "2026-06-01,Subscription A,499.00,Debit\n"
        "2026-06-15,Subscription B,799.00,Debit\n"
    ).encode("utf-8")

    # First import
    r1 = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_bytes), "subs.csv")},
        content_type="multipart/form-data",
    )
    res1 = r1.get_json()
    assert res1["inserted"] == 2
    assert res1["duplicate"] == 0

    # Second import with exact same file
    r2 = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_bytes), "subs.csv")},
        content_type="multipart/form-data",
    )
    res2 = r2.get_json()
    assert res2["inserted"] == 0
    assert res2["duplicate"] == 2
    assert res2["status"] == "all_duplicates"

    # Verify database count is still 2
    txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    assert len(txns) == 2


# ---------------------------------------------------------------------------
# Scenario 7: Preview Cancel / Clear Cleanup (Read-Only Safety)
# ---------------------------------------------------------------------------
def test_scenario_07_preview_cancel_leaves_db_untouched(client):
    token = _setup_user(client, "user_sc07")
    csv_bytes = "Date,Description,Amount,Type\n2026-09-01,Test Store,500.00,Debit\n".encode("utf-8")

    # Preview CSV
    prev_resp = client.post(
        "/api/transactions/import/csv/preview",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_bytes), "preview.csv")},
        content_type="multipart/form-data",
    )
    assert prev_resp.status_code == 200
    prev_data = prev_resp.get_json()
    assert prev_data["provider"] == "csv"
    assert prev_data["valid_count"] == 1
    assert len(prev_data["transactions"]) == 1

    # Database must remain completely empty (0 transactions)
    txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    assert len(txns) == 0


# ---------------------------------------------------------------------------
# Scenario 8: Date-Range Variations in CSV
# ---------------------------------------------------------------------------
def test_scenario_08_csv_date_format_variations():
    assert clean_date("15/08/2026") == "2026-08-15"
    assert clean_date("15-08-2026") == "2026-08-15"
    assert clean_date("2026-08-15") == "2026-08-15"
    assert clean_date("15 Aug 2026") == "2026-08-15"
    assert clean_date("15-Aug-2026") == "2026-08-15"
    assert clean_date("15 August 2026") == "2026-08-15"


# ---------------------------------------------------------------------------
# Scenario 9: Split Debit/Credit Columns in CSV
# ---------------------------------------------------------------------------
def test_scenario_09_split_debit_credit_columns():
    df = pd.DataFrame(
        [
            {"Transaction Date": "2026-10-01", "Narration": "Salary", "Debit": "", "Credit": "50000.00"},
            {"Transaction Date": "2026-10-05", "Narration": "Grocery", "Debit": "2500.00", "Credit": ""},
        ]
    )
    norm = normalize_columns(df)
    assert "amount" in norm.columns
    assert "type" in norm.columns
    assert list(norm["amount"]) == [50000.0, 2500.0]
    assert list(norm["type"]) == ["credit", "debit"]


# ---------------------------------------------------------------------------
# Scenario 10: Currency Formatting & Commas in Amounts
# ---------------------------------------------------------------------------
def test_scenario_10_currency_formatting_cleaning():
    assert clean_amount("₹1,500.00") == 1500.0
    assert clean_amount("INR 25,000.50") == 25000.50
    assert clean_amount("$49.99") == 49.99
    assert clean_amount("Rs. 3,200") == 3200.0
    assert clean_amount("1,00,000.00") == 100000.0


# ---------------------------------------------------------------------------
# Scenario 11: Row Rejection Reasons in CSV
# ---------------------------------------------------------------------------
def test_scenario_11_csv_rejection_reasons(client):
    token = _setup_user(client, "user_sc11")
    csv_bytes = (
        "Date,Description,Amount,Type\n"
        "2026-10-01,Valid Record,100.00,Debit\n"
        "invalid-date,Bad Date,200.00,Debit\n"
        "2026-10-03,Zero Amount,0.00,Debit\n"
    ).encode("utf-8")

    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_bytes), "partially_invalid.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    res = r.get_json()
    assert res["inserted"] == 1
    assert res["invalid"] == 2
    assert len(res["invalid_reasons"]) == 2
    assert "Row 2: Invalid date" in res["invalid_reasons"][0]
    assert "Row 3: Non-positive amount" in res["invalid_reasons"][1]


# ---------------------------------------------------------------------------
# Scenario 12: Statement Upload Focus Filtering
# ---------------------------------------------------------------------------
def test_scenario_12_statement_upload_focus_filtering(client):
    token = _setup_user(client, "user_sc12")
    # Upload statement 1 (January)
    csv1 = "Date,Description,Amount,Type\n2026-01-10,Jan Expense,1500.00,Debit\n".encode("utf-8")
    imp1 = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv1), "jan.csv")},
        content_type="multipart/form-data",
    ).get_json()["import_id"]

    # Upload statement 2 (February)
    csv2 = "Date,Description,Amount,Type\n2026-02-10,Feb Expense,2500.00,Debit\n".encode("utf-8")
    imp2 = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv2), "feb.csv")},
        content_type="multipart/form-data",
    ).get_json()["import_id"]

    # Focus statement 1
    s1 = client.get(f"/api/transactions/summary?import_id={imp1}", headers=_auth_headers(token)).get_json()
    assert s1["total_debit"] == 1500.0
    assert s1["scoped_months"] == ["2026-01"]

    # Focus statement 2
    s2 = client.get(f"/api/transactions/summary?import_id={imp2}", headers=_auth_headers(token)).get_json()
    assert s2["total_debit"] == 2500.0
    assert s2["scoped_months"] == ["2026-02"]


# ---------------------------------------------------------------------------
# Scenario 13: Source Provider Scope Filtering
# ---------------------------------------------------------------------------
def test_scenario_13_source_provider_scope_filtering(client):
    token = _setup_user(client, "user_sc13")
    client.post("/api/transactions/manual", headers=_auth_headers(token), json={"txn_date": "2026-11-01", "merchant": "GPay item", "amount": 100.0, "source_provider": "google_pay"})
    client.post("/api/transactions/manual", headers=_auth_headers(token), json={"txn_date": "2026-11-02", "merchant": "PhonePe item", "amount": 200.0, "source_provider": "phonepe"})
    client.post("/api/transactions/manual", headers=_auth_headers(token), json={"txn_date": "2026-11-03", "merchant": "CSV item", "amount": 300.0, "source_provider": "csv"})
    client.post("/api/transactions/manual", headers=_auth_headers(token), json={"txn_date": "2026-11-04", "merchant": "Manual item", "amount": 400.0, "source_provider": "manual"})

    # Check each isolated filter
    res_gpay = client.get("/api/transactions/summary?provider=google_pay", headers=_auth_headers(token)).get_json()
    assert res_gpay["total_debit"] == 100.0

    res_phonepe = client.get("/api/transactions/summary?provider=phonepe", headers=_auth_headers(token)).get_json()
    assert res_phonepe["total_debit"] == 200.0

    res_csv = client.get("/api/transactions/summary?provider=csv", headers=_auth_headers(token)).get_json()
    assert res_csv["total_debit"] == 300.0

    res_manual = client.get("/api/transactions/summary?provider=manual", headers=_auth_headers(token)).get_json()
    assert res_manual["total_debit"] == 400.0


# ---------------------------------------------------------------------------
# Scenario 14: Dynamic Financial Formulas (Zero Hardcoding)
# ---------------------------------------------------------------------------
def test_scenario_14_dynamic_financial_formulas(client):
    token = _setup_user(client, "user_sc14")
    # Test with arbitrary dynamic values: Income=72,345, Budget=21,500, Consumption=14,200
    client.post(
        "/api/transactions/budget",
        headers=_auth_headers(token),
        json={"monthly_income": 72345.0, "monthly_budget": 21500.0},
    )
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-12-05", "merchant": "Consulting Fee", "amount": 14200.0, "category": "Bills & Utilities"},
    )

    summary = client.get("/api/transactions/summary?month=2026-12", headers=_auth_headers(token)).get_json()
    assert summary["consumption_debit"] == 14200.0
    assert summary["estimated_savings"] == 72345.0 - 14200.0  # 58,145.0
    tracker = summary["budget_tracker"]
    assert tracker["monthly_budget"] == 21500.0
    assert tracker["remaining_budget"] == 21500.0 - 14200.0  # 7,300.0
    assert tracker["status"] == "within_budget"


# ---------------------------------------------------------------------------
# Scenario 15: Safe Category Corrections & Recategorization
# ---------------------------------------------------------------------------
def test_scenario_15_safe_recategorization_preserves_user_rules(client):
    token = _setup_user(client, "user_sc15")
    # Create an ambiguous merchant
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-10-10", "merchant": "XYZ Tech Services", "amount": 1500.0, "category": "Others"},
    )
    txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    t_id = txns[0]["id"]

    # Explicit user correction to "Bills & Utilities"
    client.patch(
        f"/api/transactions/{t_id}",
        headers=_auth_headers(token),
        json={"category": "Bills & Utilities"},
    )

    # Trigger automatic recategorization
    client.post("/api/transactions/recategorize", headers=_auth_headers(token))

    # Verify user correction was preserved
    updated_txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    assert updated_txns[0]["category"] == "Bills & Utilities"


# ---------------------------------------------------------------------------
# Scenario 16: Production SQLite Database Protection
# ---------------------------------------------------------------------------
def test_scenario_16_production_db_remains_intact():
    prod_db_path = ROOT / "data" / "finance.db"
    assert prod_db_path.is_file(), f"Production DB {prod_db_path} must exist"

    conn = sqlite3.connect(str(prod_db_path))
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM transactions")
    count = cur.fetchone()[0]

    # The production database contains at least 1,124 genuine transactions (1,124 for users 1 & 8, plus user 9)
    cur.execute("SELECT COUNT(*) FROM transactions WHERE user_id IN (1, 8)")
    orig_count = cur.fetchone()[0]
    conn.close()

    assert orig_count == 1124, f"Original 1,124 user transactions must remain intact, found {orig_count}"
    assert count >= 1124, f"Production DB count must be at least 1124, found {count}"
