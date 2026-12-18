from __future__ import annotations

import io
import sqlite3
import pandas as pd
import pytest

from backend.services.finance_analytics import compute_period_metrics
from backend.services.ml_service import (
    classify_merchant,
    build_prediction_features,
    predict_next_month_expense,
    PredictionError,
)
from backend.services.transaction_service import (
    _resolve_category,
    import_csv_transactions,
    reclassify_user_transactions,
    update_transaction,
)
from config.categories import NON_CONSUMPTION_DEBIT_CATEGORIES, UNCATEGORIZED
from config.merchant_rules import normalize_merchant_name, is_personal_transfer, is_own_account_transfer


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_financial_calculations_comprehensive():
    """Verify total debits, total credits, consumption, transfers, refunds, net cash flow."""
    txns = [
        {"txn_date": "2026-07-01", "merchant": "Swiggy", "amount": 500.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-07-05", "merchant": "Swathi Ake", "amount": 15000.0, "direction": "debit", "category": "Personal Transfer"},
        {"txn_date": "2026-07-10", "merchant": "sindhu", "amount": 1000.0, "direction": "debit", "category": "Own Account Transfer"},
        {"txn_date": "2026-07-15", "merchant": "Sreedattha College", "amount": 60000.0, "direction": "debit", "category": "Education"},
        {"txn_date": "2026-07-20", "merchant": "Pothapragada Jyothirmayi", "amount": 75000.0, "direction": "credit", "category": "Personal Transfer"},
        {"txn_date": "2026-07-25", "merchant": "Meesho", "amount": 419.0, "direction": "credit", "category": "Refund"},
    ]
    df = pd.DataFrame(txns)

    # 1. Single month metrics (July 2026)
    m = compute_period_metrics(df, selected_month="2026-07", user_monthly_income=80000.0, user_monthly_budget=70000.0)
    assert m["total_debit"] == 76500.0
    assert m["total_credit"] == 75419.0
    # Consumption should exclude Personal Transfer and Own Account Transfer
    assert m["consumption_debit"] == 60500.0
    assert m["personal_transfers"] == 15000.0
    assert m["own_account_transfers"] == 1000.0
    assert m["refunds"] == 419.0
    assert m["net_cash_flow"] == 75419.0 - 76500.0
    # Estimated savings: income (80,000) - consumption (60,500) = 19,500
    assert m["estimated_savings"] == 19500.0
    # Budget risk: consumption (60,500) < budget (70,000) -> low
    assert m["budget_risk"] == "low"
    assert "Food" in m["category_totals"]
    assert "Education" in m["category_totals"]
    assert "Personal Transfer" not in m["category_totals"]


def test_period_filtering_1m_3m_6m():
    """Verify 1m, 3m, 6m filtering respects scoped months without fabricating missing data."""
    rows = []
    months = ["2026-01", "2026-02", "2026-04", "2026-05", "2026-06", "2026-07"]
    for i, m in enumerate(months, start=1):
        rows.append({"txn_date": f"{m}-10", "merchant": "Swiggy", "amount": 1000.0 * i, "direction": "debit", "category": "Food"})
    df = pd.DataFrame(rows)

    # 1m period
    p1 = compute_period_metrics(df, period="1m")
    assert p1["month_count"] == 1
    assert p1["scoped_months"] == ["2026-07"]
    assert p1["consumption_debit"] == 6000.0

    # 3m period
    p3 = compute_period_metrics(df, period="3m")
    assert p3["month_count"] == 3
    assert p3["scoped_months"] == ["2026-05", "2026-06", "2026-07"]
    assert p3["consumption_debit"] == 4000.0 + 5000.0 + 6000.0

    # 6m period
    p6 = compute_period_metrics(df, period="6m")
    assert p6["month_count"] == 6
    assert p6["scoped_months"] == months

    # Missing month detection (March 2026 was skipped in dataset)
    assert "2026-03" in p6["missing_months"]


def test_merchant_rules_and_p2p_heuristics():
    """Verify merchant rules catch key real-world providers and separate P2P payments."""
    # Known merchants
    cat, _ = classify_merchant("SREEDATTHA INSTITUTE OF ENGINEERING AND SCIENCE")
    assert cat == "Education"

    cat, _ = classify_merchant("ROPPEN TRANSPORTATION SERVICES PRIVATE LIMITED")
    assert cat == "Transport"

    cat, _ = classify_merchant("BHASKAR SUPER MARKET")
    assert cat == "Groceries"

    cat, _ = classify_merchant("SRI SIDDHI VINAYAKA FILLING STATION")
    assert cat == "Fuel"

    cat, _ = classify_merchant("COMMISSIONER ESD MEESEVA")
    assert cat == "Utilities"

    cat, _ = classify_merchant("OPPO Mobiles India Private Limited")
    assert cat == "Shopping"

    cat, _ = classify_merchant("16554 Apollo Pharmacy")
    assert cat == "Healthcare"

    cat, _ = classify_merchant("Trends Hyderabad T564")
    assert cat == "Shopping"

    cat, _ = classify_merchant("Bundl Technologies pvt Ltd")
    assert cat == "Food"

    # Own account transfer
    cat, _ = classify_merchant("sindhu", username="sindhu")
    assert cat == "Own Account Transfer"

    # Refund
    cat, _ = classify_merchant("Refund from Merchant")
    assert cat == "Refund"

    # Personal Transfer (Honorific)
    cat, _ = classify_merchant("Ms Thaanikonda Veronika Reachal")
    assert cat == "Personal Transfer"

    # Personal Transfer (2-4 name tokens with no business words)
    cat, _ = classify_merchant("Metikal Karthik")
    assert cat == "Personal Transfer"


def test_api_recategorize_and_correction_propagation(client):
    """Verify category correction updates all matching merchant transactions and reclassify API."""
    client.post("/api/auth/register", json={"username": "catuser", "password": "secret1"})
    r = client.post("/api/auth/login", json={"username": "catuser", "password": "secret1"})
    token = r.get_json()["token"]

    # Add 2 transactions with same merchant
    r1 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-07-01", "merchant": "Special Shop", "amount": 100, "category": "Uncategorized", "direction": "debit"},
    )
    t1_id = r1.get_json()["id"]

    r2 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-07-02", "merchant": "Special Shop", "amount": 200, "category": "Uncategorized", "direction": "debit"},
    )
    t2_id = r2.get_json()["id"]

    # Patch transaction 1 with category 'Shopping'
    patch_res = client.patch(
        f"/api/transactions/{t1_id}",
        headers=_auth_headers(token),
        json={"category": "Shopping", "merchant": "Special Shop"},
    )
    assert patch_res.status_code == 200

    # Verify transaction 2 was also updated due to merchant propagation
    txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    by_id = {t["id"]: t for t in txns}
    assert by_id[t1_id]["category"] == "Shopping"
    assert by_id[t2_id]["category"] == "Shopping"

    # Test recategorize endpoint
    re_res = client.post("/api/transactions/recategorize", headers=_auth_headers(token))
    assert re_res.status_code == 200
    assert re_res.get_json()["message"] == "recategorized"


def test_prediction_baselines_and_warnings():
    """Verify prediction compares against latest recorded month and separates consumption from total debits."""
    rows = [
        {"txn_date": "2026-06-15", "amount": 15000.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-07-15", "amount": 14000.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-08-15", "amount": 14500.0, "direction": "debit", "category": "Food"},
        # Add a personal transfer in August to test transfer exclusion in prediction
        {"txn_date": "2026-08-20", "amount": 5000.0, "direction": "debit", "category": "Personal Transfer"},
    ]
    df = pd.DataFrame(rows)

    res = predict_next_month_expense(df, income=50000.0, budget=25000.0)
    assert res["status"] == "ml_prediction"
    assert res["reference_month"] == "2026-08"
    assert res["predicted_for_month"] == "2026-09"
    # Latest month consumption should exclude the 5,000 personal transfer
    assert res["baseline_latest_consumption"] == 14500.0
    assert res["baseline_latest_total_debit"] == 19500.0
    assert res["baseline_prev_consumption"] == 14000.0
    assert res["baseline_historical_avg_consumption"] == pytest.approx(14500.0, rel=0.1)
    assert res["baseline_historical_avg_debit"] > res["baseline_historical_avg_consumption"]


def test_all_history_and_monthly_breakdown_consistency():
    """Verify that sum of monthly breakdown consumption matches all-history consumption and category totals."""
    txns = [
        {"txn_date": "2026-02-10", "merchant": "Zepto", "amount": 1000.0, "direction": "debit", "category": "Groceries"},
        {"txn_date": "2026-02-15", "merchant": "Swathi", "amount": 2000.0, "direction": "debit", "category": "Personal Transfer"},
        {"txn_date": "2026-04-05", "merchant": "College", "amount": 20000.0, "direction": "debit", "category": "Education"},
        {"txn_date": "2026-05-12", "merchant": "Rapido", "amount": 150.0, "direction": "debit", "category": "Transport"},
        {"txn_date": "2026-06-20", "merchant": "Zomato", "amount": 450.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-07-01", "merchant": "Apollo", "amount": 350.0, "direction": "debit", "category": "Healthcare"},
        {"txn_date": "2026-08-10", "merchant": "Savas Tech", "amount": 15000.0, "direction": "debit", "category": "Finance"},
        {"txn_date": "2026-09-02", "merchant": "Swiggy", "amount": 300.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-09-10", "merchant": "Karthik", "amount": 10000.0, "direction": "debit", "category": "Personal Transfer"},
        {"txn_date": "2026-09-15", "merchant": "Meesho", "amount": 200.0, "direction": "credit", "category": "Refund"},
    ]
    df = pd.DataFrame(txns)

    summary = compute_period_metrics(df, period="all")
    # All-history consumption must equal sum of monthly breakdown consumption
    breakdown_consumption_sum = sum(m["consumption_debit"] for m in summary["monthly_breakdown"])
    assert breakdown_consumption_sum == pytest.approx(summary["consumption_debit"])
    # Category totals sum must equal all-history consumption
    category_sum = sum(summary["category_totals"].values())
    assert category_sum == pytest.approx(summary["consumption_debit"])
    # March was omitted and should be detected as missing
    assert "2026-03" in summary["missing_months"]
    # Transfers must not be in consumption
    assert summary["personal_transfers"] == 12000.0
    assert summary["total_debit"] == 49250.0
    assert summary["consumption_debit"] == 49250.0 - 12000.0


def test_category_correction_and_deletion_controls_isolated(client):
    """Verify category correction and deletion controls using isolated test database."""
    client.post("/api/auth/register", json={"username": "ctrluser", "password": "password123"})
    r = client.post("/api/auth/login", json={"username": "ctrluser", "password": "password123"})
    token = r.get_json()["token"]

    # 1. Create transactions
    r1 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-06-01", "merchant": "SAVAS TECH SOLUTION PVT LTD", "amount": 15000.0, "category": "Finance", "direction": "debit"},
    )
    t1_id = r1.get_json()["id"]

    r2 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-08-01", "merchant": "SAVAS TECH SOLUTION PVT LTD", "amount": 15000.0, "category": "Finance", "direction": "debit"},
    )
    t2_id = r2.get_json()["id"]

    r3 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-09-01", "merchant": "Swiggy", "amount": 500.0, "category": "Food", "direction": "debit"},
    )
    t3_id = r3.get_json()["id"]

    # Verify initial summary
    sum1 = client.get("/api/transactions/summary", headers=_auth_headers(token)).get_json()
    assert sum1["consumption_debit"] == 30500.0
    assert sum1["category_totals"]["Finance"] == 30000.0
    assert sum1["category_totals"]["Food"] == 500.0

    # 2. Test Category Correction Control (reclassify Finance -> Education)
    patch_res = client.patch(
        f"/api/transactions/{t1_id}",
        headers=_auth_headers(token),
        json={"category": "Education", "merchant": "SAVAS TECH SOLUTION PVT LTD"},
    )
    assert patch_res.status_code == 200

    # Verify category propagation across all matching records
    txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    by_id = {t["id"]: t for t in txns}
    assert by_id[t1_id]["category"] == "Education"
    assert by_id[t2_id]["category"] == "Education"

    # Verify summary updated category distribution
    sum2 = client.get("/api/transactions/summary", headers=_auth_headers(token)).get_json()
    assert sum2["consumption_debit"] == 30500.0
    assert "Finance" not in sum2["category_totals"]
    assert sum2["category_totals"]["Education"] == 30000.0

    # 3. Test Deletion Control (delete Swiggy transaction)
    del_res = client.delete(f"/api/transactions/{t3_id}", headers=_auth_headers(token))
    assert del_res.status_code == 200

    # Verify transaction list no longer contains t3
    txns_after = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()["transactions"]
    assert all(t["id"] != t3_id for t in txns_after)

    # Verify summary updated without deleted transaction
    sum3 = client.get("/api/transactions/summary", headers=_auth_headers(token)).get_json()
    assert sum3["consumption_debit"] == 30000.0
    assert "Food" not in sum3["category_totals"]
    assert sum3["total_debit"] == 30000.0


def test_transaction_search_and_filtering(client):
    """Verify search, category filter, direction filter, and date filters on transactions."""
    reg = client.post(
        "/api/auth/register",
        json={"username": "filter_user", "password": "Password123!"},
    )
    user_id = reg.get_json()["user_id"]
    token = client.post(
        "/api/auth/login",
        json={"username": "filter_user", "password": "Password123!"},
    ).get_json()["token"]

    # Insert varied transactions
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-05-10", "merchant": "Amazon Shopping", "amount": 1500.0, "category": "Shopping", "direction": "debit"},
    )
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-05-15", "merchant": "Zomato Food Delivery", "amount": 450.0, "category": "Food & Dining", "direction": "debit"},
    )
    client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-05-20", "merchant": "Salary Credit Employer", "amount": 50000.0, "category": "Salary", "direction": "credit"},
    )

    # 1. Test search filter
    r_search = client.get("/api/transactions/?search=Zomato", headers=_auth_headers(token))
    res = r_search.get_json()["transactions"]
    assert len(res) == 1
    assert res[0]["merchant"] == "Zomato Food Delivery"

    # 2. Test category filter
    r_cat = client.get("/api/transactions/?category=Shopping", headers=_auth_headers(token))
    res_cat = r_cat.get_json()["transactions"]
    assert len(res_cat) == 1
    assert res_cat[0]["merchant"] == "Amazon Shopping"

    # 3. Test direction filter
    r_credit = client.get("/api/transactions/?direction=credit", headers=_auth_headers(token))
    res_credit = r_credit.get_json()["transactions"]
    assert len(res_credit) == 1
    assert res_credit[0]["merchant"] == "Salary Credit Employer"

    # 4. Test date range filter
    r_date = client.get("/api/transactions/?start_date=2026-05-12&end_date=2026-05-18", headers=_auth_headers(token))
    res_date = r_date.get_json()["transactions"]
    assert len(res_date) == 1
    assert res_date[0]["merchant"] == "Zomato Food Delivery"


