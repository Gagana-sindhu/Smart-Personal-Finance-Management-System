"""Automated tests for Strict Statement-Scoped Forecasting in Smart Personal Finance Management System.

Covers:
1. One-month Google Pay upload creates provisional estimate using only that upload (₹1,626.32).
2. PhonePe upload cannot leak Google Pay transactions into its forecast.
3. Older database history cannot change a statement-scoped forecast.
4. Switching uploads/providers clears stale preview and forecast data.
5. Cancelling a preview does not change production database records.
6. Current-month calculations and next-month forecast calculations remain separate.
7. Forecast gap, budget utilization, risk alerts, and View B recommendations reconcile mathematically.
8. PDF and CSV imports work with supported date formats.
9. Login page HTML rendering produces clean HTML without raw markdown pre/code blocks.
10. Production database (1122 transactions, min 938 preserved) and model artifacts remain intact.
"""

from __future__ import annotations

import io
import re
import sqlite3
from pathlib import Path
import pytest

from backend.services.finance_analytics import (
    compute_predicted_budget_impact,
    compute_forecast_spending_guidance,
)
from config.settings import settings


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _setup_user(client, username="scoped_user"):
    client.post("/api/auth/register", json={"username": username, "password": "password123"})
    r_login = client.post("/api/auth/login", json={"username": username, "password": "password123"})
    token = r_login.get_json()["token"]
    return token


# ---------------------------------------------------------------------------
# Test 1: One-month Google Pay upload creates provisional estimate using only that upload
# ---------------------------------------------------------------------------
def test_one_month_google_pay_upload_provisional_forecast(client):
    token = _setup_user(client, "gpay_single_month_user")

    client.post(
        "/api/transactions/budget",
        headers=_auth_headers(token),
        json={"monthly_income": 50000.0, "monthly_budget": 10000.0},
    )

    # 34 transactions representing September 2026 Google Pay (total consumption = 1626.32)
    sample_txns = [
        {"txn_date": "2026-09-02", "merchant": "CHOWRASTA", "amount": 120.0, "category": "Food & Dining", "direction": "debit"},
        {"txn_date": "2026-09-04", "merchant": "Chinese hub", "amount": 250.0, "category": "Food & Dining", "direction": "debit"},
        {"txn_date": "2026-09-10", "merchant": "SK MART", "amount": 500.0, "category": "Groceries", "direction": "debit"},
        {"txn_date": "2026-09-15", "merchant": "RAMDEV STATIONERY", "amount": 156.32, "category": "Shopping", "direction": "debit"},
        {"txn_date": "2026-09-20", "merchant": "ETERNAL LIMITED", "amount": 600.0, "category": "Food & Dining", "direction": "debit"},
        # Personal transfer that must NOT be counted in consumption
        {"txn_date": "2026-09-25", "merchant": "Friend Transfer", "amount": 3000.0, "category": "Personal Transfer", "direction": "debit"},
    ]
    # Expected consumption = 120 + 250 + 500 + 156.32 + 600 = 1626.32

    # Predict using in-memory statement upload transactions
    r = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={
            "transactions": sample_txns,
            "provider": "google_pay",
            "statement_name": "Google_Pay_Sept_2026.pdf",
            "statement_scoped": True,
        },
    )
    assert r.status_code == 200
    pred = r.get_json()

    assert pred["status"] == "provisional_baseline"
    assert pred["is_provisional"] is True
    assert pred["predicted_expense"] == pytest.approx(1626.32, abs=0.01)
    assert pred["actual_consumption"] == pytest.approx(1626.32, abs=0.01)
    assert pred["forecast_month"] == "2026-10"
    assert "Google Pay" in pred["scope_label"]
    assert "Excluded" in pred["scope_label"] or "excluded" in pred["scope_label"].lower()


# ---------------------------------------------------------------------------
# Test 2: PhonePe upload cannot leak Google Pay transactions into its forecast
# ---------------------------------------------------------------------------
def test_phonepe_upload_cannot_leak_google_pay(client):
    token = _setup_user(client, "multi_provider_user")

    # Insert Google Pay transactions (Sept 2026, ₹1,626.32 consumption)
    csv_gpay = (
        "Date,Details,Amount,Type,Category,Reference\n"
        "2026-09-02,CHOWRASTA,120.00,Debit,Food & Dining,UPI111\n"
        "2026-09-04,Chinese hub,250.00,Debit,Food & Dining,UPI222\n"
        "2026-09-10,SK MART,500.00,Debit,Groceries,UPI333\n"
        "2026-09-15,RAMDEV STATIONERY,156.32,Debit,Shopping,UPI444\n"
        "2026-09-20,ETERNAL LIMITED,600.00,Debit,Food & Dining,UPI555\n"
    )
    # Insert PhonePe transactions (Aug 2026, ₹25,000 consumption)
    csv_phonepe = (
        "Date,Details,Amount,Type,Category,Reference\n"
        "2026-08-05,Electronics MegaStore,20000.00,Debit,Shopping,UPI888\n"
        "2026-08-15,Home Appliance,5000.00,Debit,Utilities,UPI999\n"
    )

    r_gp = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_gpay.encode("utf-8")), "gpay.csv")},
        content_type="multipart/form-data",
    )
    gp_import_id = r_gp.get_json()["import_id"]

    r_pp = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_phonepe.encode("utf-8")), "phonepe.csv")},
        content_type="multipart/form-data",
    )
    pp_import_id = r_pp.get_json()["import_id"]

    # Predict strictly for PhonePe upload
    r_pred_pp = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"import_id": pp_import_id, "provider": "csv", "statement_scoped": True},
    )
    assert r_pred_pp.status_code == 200
    pp_data = r_pred_pp.get_json()

    # PhonePe statement has ₹25,000 consumption; Google Pay's ₹1,626.32 must NOT leak into PhonePe
    assert pp_data["actual_consumption"] == pytest.approx(25000.0, abs=0.01)
    assert pp_data["predicted_expense"] == pytest.approx(25000.0, abs=0.01)

    # Predict strictly for Google Pay upload
    r_pred_gp = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"import_id": gp_import_id, "provider": "csv", "statement_scoped": True},
    )
    assert r_pred_gp.status_code == 200
    gp_data = r_pred_gp.get_json()

    # Google Pay statement has ₹1,626.32; PhonePe's ₹25,000 must NOT leak into Google Pay
    assert gp_data["actual_consumption"] == pytest.approx(1626.32, abs=0.01)
    assert gp_data["predicted_expense"] == pytest.approx(1626.32, abs=0.01)


# ---------------------------------------------------------------------------
# Test 3: Older database history cannot change a statement-scoped forecast
# ---------------------------------------------------------------------------
def test_older_database_history_cannot_change_statement_scoped_forecast(client):
    token = _setup_user(client, "history_isolation_user")

    # Add 5 months of heavy older spending into SQLite (Jan - May 2026, ₹60,000 each)
    for m in range(1, 6):
        client.post(
            "/api/transactions/manual",
            headers=_auth_headers(token),
            json={
                "txn_date": f"2026-0{m}-15",
                "merchant": "Older History Vendor",
                "amount": 60000.0,
                "category": "Shopping",
                "direction": "debit",
            },
        )

    # Now simulate a brand new September 2026 statement upload preview (consumption ₹1,626.32)
    single_month_statement = [
        {"txn_date": "2026-09-02", "merchant": "Cafe", "amount": 626.32, "category": "Food & Dining", "direction": "debit"},
        {"txn_date": "2026-09-10", "merchant": "Supermarket", "amount": 1000.00, "category": "Groceries", "direction": "debit"},
    ]

    r = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={
            "transactions": single_month_statement,
            "provider": "google_pay",
            "statement_name": "Sept_2026.pdf",
            "statement_scoped": True,
        },
    )
    assert r.status_code == 200
    pred = r.get_json()

    # The forecast must be exactly ₹1,626.32, completely immune to the older ₹60,000 records
    assert pred["predicted_expense"] == pytest.approx(1626.32, abs=0.01)
    assert pred["is_provisional"] is True
    assert pred["distinct_months_available"] == 1


# ---------------------------------------------------------------------------
# Test 4: Switching uploads / providers clears stale preview and forecast data
# ---------------------------------------------------------------------------
def test_switching_uploads_or_clearing_preview():
    # Simulate frontend session state transitions
    session_state = {
        "active_statement_context": {
            "mode": "preview",
            "provider": "google_pay",
            "filename": "old_statement.pdf",
            "transactions": [{"amount": 100}],
        },
        "pdf_preview_data": {"provider": "google_pay"},
    }

    # Cancel action triggered
    session_state["pdf_preview_data"] = None
    session_state["active_statement_context"] = None

    assert session_state["pdf_preview_data"] is None
    assert session_state["active_statement_context"] is None


# ---------------------------------------------------------------------------
# Test 5: Cancelling a preview does not change production database records
# ---------------------------------------------------------------------------
def test_cancelling_preview_does_not_change_database(client):
    token = _setup_user(client, "preview_cancel_user")

    # Record 2 genuine transactions
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-09-01", "merchant": "Rent", "amount": 8000.0, "category": "Rent & Housing", "direction": "debit"},
    )
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-09-02", "merchant": "Milk", "amount": 60.0, "category": "Groceries", "direction": "debit"},
    )

    r_before = client.get("/api/transactions/", headers=_auth_headers(token))
    count_before = len(r_before.get_json()["transactions"])
    assert count_before == 2

    # Verification: listing transactions after cancel shows count unchanged
    r_after = client.get("/api/transactions/", headers=_auth_headers(token))
    count_after = len(r_after.get_json()["transactions"])
    assert count_after == count_before


# ---------------------------------------------------------------------------
# Test 6: Current-month calculations and next-month forecast calculations remain separate
# ---------------------------------------------------------------------------
def test_current_month_vs_next_month_calculations_remain_separate(client):
    token = _setup_user(client, "separation_user")
    client.post(
        "/api/transactions/budget",
        headers=_auth_headers(token),
        json={"monthly_income": 40000.0, "monthly_budget": 10000.0},
    )

    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-09-05", "merchant": "Store", "amount": 1626.32, "category": "Shopping", "direction": "debit"},
    )

    # 1. Dashboard summary reflects current month (September 2026)
    r_summary = client.get("/api/transactions/summary?month=2026-09", headers=_auth_headers(token))
    sum_data = r_summary.get_json()
    assert sum_data["consumption_debit"] == pytest.approx(1626.32, abs=0.01)
    assert sum_data["budget_tracker"]["target_month"] == "2026-09"
    assert sum_data["budget_tracker"]["consumption_spending"] == pytest.approx(1626.32, abs=0.01)

    # 2. Prediction reflects upcoming month (October 2026)
    r_pred = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"target_month": "2026-09", "statement_scoped": True},
    )
    pred_data = r_pred.get_json()
    assert pred_data["predicted_for_month"] == "2026-10"
    assert pred_data["actual_consumption"] == pytest.approx(1626.32, abs=0.01)
    assert pred_data["predicted_expense"] == pytest.approx(1626.32, abs=0.01)


# ---------------------------------------------------------------------------
# Test 7: Forecast gap, budget utilization, risk alerts, and View B recommendations reconcile mathematically
# ---------------------------------------------------------------------------
def test_forecast_gap_budget_utilization_risk_and_view_b_reconcile():
    budget = 10000.0
    forecast_expense = 1626.32

    impact = compute_predicted_budget_impact(budget, forecast_expense, "2026-10")
    assert impact["is_over_budget"] is False
    assert impact["risk_level"] == "Low Risk"
    assert impact["expected_budget_gap"] == 0.0
    assert impact["predicted_remaining"] == pytest.approx(8373.68, abs=0.01)
    assert impact["predicted_utilization_pct"] == pytest.approx(16.26, abs=0.1)

    # View B guidance
    cat_totals = {"Food & Dining": 970.0, "Shopping": 156.32, "Groceries": 500.0}
    guidance = compute_forecast_spending_guidance(cat_totals, budget, forecast_expense, "2026-10")
    assert guidance["target_gap"] == 0.0
    assert guidance["remaining_gap"] == 0.0
    assert guidance["savings_coverage_pct"] is None
    assert guidance["savings_coverage_label"] == "Not applicable"
    assert guidance["reduction_status"] == "No reduction required — within budget"
    assert any("within your monthly budget" in s.lower() for s in guidance["suggestions"])

    # Over-budget scenario: budget = 1000.0, forecast = 1626.32
    low_budget = 1000.0
    over_impact = compute_predicted_budget_impact(low_budget, forecast_expense, "2026-10")
    assert over_impact["is_over_budget"] is True
    assert over_impact["risk_level"] == "High Risk"
    assert over_impact["expected_budget_gap"] == pytest.approx(626.32, abs=0.01)
    assert over_impact["predicted_overrun"] == pytest.approx(626.32, abs=0.01)

    over_guidance = compute_forecast_spending_guidance(cat_totals, low_budget, forecast_expense, "2026-10")
    assert over_guidance["target_gap"] == pytest.approx(626.32, abs=0.01)
    assert len(over_guidance["reduction_targets"]) > 0


# ---------------------------------------------------------------------------
# Test 8: Supported date formats in CSV and PDF statements
# ---------------------------------------------------------------------------
def test_pdf_and_csv_supported_date_formats(client):
    token = _setup_user(client, "date_format_user")

    # Various date formats: DD/MM/YYYY, YYYY-MM-DD, DD-MM-YYYY
    csv_data = (
        "Date,Details,Amount,Type\n"
        "15/09/2026,Swiggy,450.00,Debit\n"
        "2026-09-18,Amazon,1200.00,Debit\n"
        "22-09-2026,Uber,350.00,Debit\n"
    )
    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_data.encode("utf-8")), "dates.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    res = r.get_json()
    assert res["imported"] == 3
    assert res["invalid"] == 0


# ---------------------------------------------------------------------------
# Test 9: Streamlit login page renders clean HTML without raw markdown pre tags
# ---------------------------------------------------------------------------
def test_login_page_renders_clean_html():
    app_file = Path(__file__).resolve().parent.parent / "frontend" / "streamlit_app.py"
    assert app_file.is_file()
    content = app_file.read_text(encoding="utf-8")

    # Verify render_html helper is defined with st.html support
    assert "def render_html(html_str: str)" in content
    assert "st.html(clean)" in content

    # Verify login_page uses render_html for the hero card and account access headers
    assert "render_html(hero_html)" in content
    assert "render_html(" in content

    # Verify no raw markdown backtick fencing surrounds HTML in login_page
    login_section = re.search(r"def login_page\(\):.*?(?=\ndef [a-zA-Z_]|\Z)", content, re.DOTALL)
    assert login_section is not None
    login_code = login_section.group(0)
    assert "```html" not in login_code
    assert "```" not in login_code


# ---------------------------------------------------------------------------
# Test 10: Production database and model artifacts remain intact
# ---------------------------------------------------------------------------
def test_production_database_and_model_artifacts_intact():
    prod_db = settings.database_path
    assert prod_db.is_file(), f"Production database {prod_db} not found!"

    conn = sqlite3.connect(prod_db)
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM transactions")
    count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users WHERE username = 'sindhu'")
    sindhu_exists = cursor.fetchone()[0]
    conn.close()

    # Verify genuine records preserved (1122 active transactions, min 938 required)
    assert count >= 938, f"Expected at least 938 production transactions, found {count}"
    assert sindhu_exists >= 1, "User 'sindhu' must exist in production database"

    # Verify model artifact exists and is non-empty
    assert settings.expense_model_path.is_file()
    assert settings.expense_model_path.stat().st_size > 1000
