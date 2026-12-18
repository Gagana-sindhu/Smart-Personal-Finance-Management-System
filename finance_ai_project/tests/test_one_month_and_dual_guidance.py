"""Tests for One-Month Data Operation, Provisional Baseline Forecasting,
Dual Spending Guidance (Current-Month vs Next-Month Forecast Optimization),
and Data Sufficiency.
"""

from __future__ import annotations

import pandas as pd
import pytest

from backend.services.finance_analytics import (
    compute_forecast_spending_guidance,
    compute_period_metrics,
    compute_spending_guidance,
)
from backend.services.ml_service import (
    PredictionError,
    predict_next_month_expense,
)


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_one_month_provisional_forecast_and_risk(client):
    """Verify that a user with only 1 month of transactions receives a valid provisional forecast and risk assessment."""
    client.post("/api/auth/register", json={"username": "onemonth_user", "password": "password123"})
    r_login = client.post("/api/auth/login", json={"username": "onemonth_user", "password": "password123"})
    token = r_login.get_json()["token"]

    # Configure income and budget
    client.post(
        "/api/transactions/budget",
        headers=_auth_headers(token),
        json={"monthly_income": 40000.0, "monthly_budget": 15000.0},
    )

    # Insert transactions strictly for a single calendar month (September 2026)
    sept_txns = [
        {"txn_date": "2026-09-02", "merchant": "Swiggy", "amount": 600.0, "category": "Food & Dining", "direction": "debit"},
        {"txn_date": "2026-09-05", "merchant": "Supermarket", "amount": 2500.0, "category": "Groceries", "direction": "debit"},
        {"txn_date": "2026-09-12", "merchant": "Zara", "amount": 3500.0, "category": "Shopping", "direction": "debit"},
        {"txn_date": "2026-09-18", "merchant": "Cinema", "amount": 800.0, "category": "Entertainment", "direction": "debit"},
        {"txn_date": "2026-09-22", "merchant": "Friend Transfer", "amount": 5000.0, "category": "Personal Transfer", "direction": "debit"},
    ]
    for t in sept_txns:
        client.post("/api/transactions/manual", headers=_auth_headers(token), json=t)

    # 1. Summary check for 1-month user
    r_sum = client.get("/api/transactions/summary", headers=_auth_headers(token))
    assert r_sum.status_code == 200
    sum_data = r_sum.get_json()
    assert sum_data["month_count"] == 1
    assert sum_data["available_months"] == ["2026-09"]
    # Total debits = 12,400. Personal transfer (5,000) excluded -> Consumption = 7,400
    assert sum_data["total_debit"] == 12400.0
    assert sum_data["consumption_debit"] == 7400.0
    assert sum_data["budget_tracker"]["monthly_budget"] == 15000.0
    assert sum_data["budget_tracker"]["remaining_budget"] == 7600.0
    assert sum_data["budget_tracker"]["status"] == "within_budget"

    # 2. Prediction check for 1-month user: MUST SUCCEED with provisional baseline forecast
    r_pred = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"income": 40000.0, "budget": 15000.0},
    )
    assert r_pred.status_code == 200
    pred_data = r_pred.get_json()
    assert pred_data["status"] == "provisional_baseline"
    assert pred_data["is_provisional"] is True
    assert pred_data["distinct_months_available"] == 1
    assert pred_data["predicted_expense"] == 7400.0
    assert pred_data["predicted_for_month"] == "2026-10"

    # Risk assessment should be available
    impact = pred_data["predicted_budget_impact"]
    assert impact["risk_level"] == "Low Risk"
    assert impact["expected_budget_gap"] == 0.0

    # Forecast guidance should be available
    f_guidance = pred_data["forecast_guidance"]
    assert f_guidance["target_gap"] == 0.0
    assert f_guidance["is_over_budget"] is False


def test_forecast_guidance_addresses_upcoming_gap():
    """Verify that forecast optimization directly targets the forecast gap, even when current month is within budget."""
    cat_totals = {
        "Shopping": 8000.0,
        "Food & Dining": 6000.0,
        "Entertainment": 3000.0,
        "Groceries": 5000.0,
        "Healthcare": 2000.0,
    }
    # Monthly budget is 20,000.
    # Current month spending might be 15,000 (within budget).
    # But next-month forecast is 24,000 -> Forecast gap is 4,000!
    forecast_guidance = compute_forecast_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=20000.0,
        predicted_expense=24000.0,
        predicted_for_month="2026-11",
    )

    assert forecast_guidance["is_over_budget"] is True
    assert forecast_guidance["target_gap"] == 4000.0
    assert forecast_guidance["required_reduction"] == 4000.0
    # Discretionary items (Shopping 8k, Food 6k, Ent 3k = 17k) at 20% = 3,400 savings
    assert forecast_guidance["combined_potential_savings"] == 3400.0
    # Remaining gap = 4,000 - 3,400 = 600
    assert forecast_guidance["remaining_gap"] == 600.0
    assert round(forecast_guidance["savings_coverage_pct"], 1) == 85.0

    # Ensure essential categories (Groceries, Healthcare) are not in reduction targets
    target_cats = [t["category"] for t in forecast_guidance["reduction_targets"]]
    assert "Groceries" not in target_cats
    assert "Healthcare" not in target_cats
    assert "Shopping" in target_cats


def test_empty_transactions_fails_gracefully():
    """Verify that a completely empty transaction history returns a clean 422 error without crashing."""
    df_empty = pd.DataFrame()
    with pytest.raises(PredictionError) as exc_info:
        predict_next_month_expense(df_empty, income=50000, budget=20000)
    assert "No transactions available" in str(exc_info.value)
