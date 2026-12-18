from __future__ import annotations

import pandas as pd
import pytest

from backend.services.finance_analytics import (
    compute_budget_tracker,
    compute_predicted_budget_impact,
    compute_category_insights,
    compute_spending_guidance,
    compute_period_metrics,
)


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_budget_tracker_below_80_percent():
    """Verify status is 'within_budget' when consumption is below 80% of budget."""
    tracker = compute_budget_tracker(monthly_budget=10000.0, consumption=5000.0, month_label="2026-09")
    assert tracker["status"] == "within_budget"
    assert tracker["utilization_pct"] == 50.0
    assert tracker["remaining_budget"] == 5000.0
    assert tracker["overrun_amount"] == 0.0
    assert tracker["alert_level"] == "success"
    assert "5,000 remaining" in tracker["status_message"]


def test_budget_tracker_between_80_and_100_percent():
    """Verify status is 'approaching_limit' when consumption is between 80% and 100%."""
    tracker = compute_budget_tracker(monthly_budget=10000.0, consumption=8500.0, month_label="2026-09")
    assert tracker["status"] == "approaching_limit"
    assert tracker["utilization_pct"] == 85.0
    assert tracker["remaining_budget"] == 1500.0
    assert tracker["overrun_amount"] == 0.0
    assert tracker["alert_level"] == "warning"
    assert "85.0%" in tracker["status_message"]
    assert "1,500" in tracker["status_message"]


def test_budget_tracker_exactly_at_limit():
    """Verify status when consumption exactly equals the budget (100%)."""
    tracker = compute_budget_tracker(monthly_budget=10000.0, consumption=10000.0, month_label="2026-09")
    assert tracker["status"] == "budget_exceeded"
    assert tracker["utilization_pct"] == 100.0
    assert tracker["remaining_budget"] == 0.0
    assert tracker["overrun_amount"] == 0.0
    assert tracker["alert_level"] == "error"
    assert "100%" in tracker["status_message"]


def test_budget_tracker_above_budget():
    """Verify status is 'budget_exceeded' with positive overrun when spending exceeds budget."""
    tracker = compute_budget_tracker(monthly_budget=10000.0, consumption=12500.0, month_label="2026-09")
    assert tracker["status"] == "budget_exceeded"
    assert tracker["utilization_pct"] == 125.0
    assert tracker["remaining_budget"] == -2500.0
    assert tracker["overrun_amount"] == 2500.0
    assert tracker["alert_level"] == "error"
    assert "2,500" in tracker["status_message"]


def test_predicted_budget_impact_above_and_below_budget():
    """Verify predicted next-month overrun warning and within-budget remaining calculations."""
    # Case A: Predicted consumption exceeds budget
    over = compute_predicted_budget_impact(monthly_budget=10000.0, predicted_expense=13797.40, target_month="2026-10")
    assert over["is_over_budget"] is True
    assert over["predicted_overrun"] == 3797.40
    assert over["predicted_utilization_pct"] == 138.0
    assert over["alert_level"] == "warning"
    assert "3,797 above your monthly budget" in over["warning_message"]

    # Case B: Predicted consumption is within budget
    under = compute_predicted_budget_impact(monthly_budget=15000.0, predicted_expense=12000.0, target_month="2026-10")
    assert under["is_over_budget"] is False
    assert under["predicted_remaining"] == 3000.0
    assert under["predicted_overrun"] == 0.0
    assert under["warning_message"] is None
    assert under["alert_level"] == "success"
    assert "3,000 remaining" in under["status_message"]


def test_missing_and_zero_budget_safe():
    """Ensure zero, negative, or None budget produces no division-by-zero errors."""
    for b in [None, 0.0, -100.0]:
        tracker = compute_budget_tracker(monthly_budget=b, consumption=3500.0, month_label="2026-09")
        assert tracker["status"] == "no_budget"
        assert tracker["utilization_pct"] is None
        assert tracker["remaining_budget"] is None
        assert tracker["progress_pct"] == 0.0
        assert tracker["alert_level"] == "info"

        impact = compute_predicted_budget_impact(monthly_budget=b, predicted_expense=4000.0)
        assert impact["predicted_utilization_pct"] is None
        assert impact["is_over_budget"] is False


def test_empty_transaction_history():
    """Ensure empty transaction dataset behaves safely across all budget intelligence functions."""
    df_empty = pd.DataFrame()
    metrics = compute_period_metrics(df_empty, user_monthly_income=50000.0, user_monthly_budget=20000.0)
    assert metrics["consumption_debit"] == 0.0
    assert metrics["budget_tracker"]["consumption_spending"] == 0.0
    assert metrics["budget_tracker"]["status"] == "within_budget"
    assert metrics["budget_tracker"]["remaining_budget"] == 20000.0
    assert metrics["spending_guidance"]["data_status"] == "insufficient"
    assert metrics["category_insights"]["highest_category"] is None


def test_monthly_filtering_single_vs_multi_month():
    """Verify single-month view isolates that month, while multi-month view tracks latest active month to avoid cumulative skew."""
    txns = [
        {"txn_date": "2026-05-10", "merchant": "Grocery store", "amount": 2000.0, "category": "Groceries", "direction": "debit"},
        {"txn_date": "2026-06-15", "merchant": "Zomato", "amount": 4000.0, "category": "Food", "direction": "debit"},
        {"txn_date": "2026-07-20", "merchant": "Myntra", "amount": 6000.0, "category": "Shopping", "direction": "debit"},
    ]
    df = pd.DataFrame(txns)

    # 1. Single month selection (June 2026)
    m_june = compute_period_metrics(df, selected_month="2026-06", user_monthly_budget=5000.0)
    assert m_june["consumption_debit"] == 4000.0
    assert m_june["budget_tracker"]["target_month"] == "2026-06"
    assert m_june["budget_tracker"]["consumption_spending"] == 4000.0
    assert m_june["budget_tracker"]["remaining_budget"] == 1000.0
    assert m_june["budget_tracker"]["utilization_pct"] == 80.0
    assert m_june["budget_tracker"]["status"] == "approaching_limit"
    # MoM compares June against May
    assert m_june["category_insights"]["comparison_month"] == "2026-05"

    # 2. Multi-month selection (All available months)
    m_all = compute_period_metrics(df, period="all", user_monthly_budget=5000.0)
    # Total consumption across all 3 months = 2000 + 4000 + 6000 = 12000
    assert m_all["consumption_debit"] == 12000.0
    # But budget tracker evaluates the latest month (July: 6000) so multi-month 12k is not compared to 5k budget!
    assert m_all["budget_tracker"]["target_month"] == "2026-07"
    assert m_all["budget_tracker"]["consumption_spending"] == 6000.0
    assert m_all["budget_tracker"]["overrun_amount"] == 1000.0
    assert m_all["budget_tracker"]["status"] == "budget_exceeded"


def test_transfers_and_refunds_excluded_from_budget_consumption():
    """Verify transfers and refunds are strictly excluded from budget tracking consumption."""
    txns = [
        {"txn_date": "2026-08-01", "merchant": "Swiggy", "amount": 500.0, "category": "Food", "direction": "debit"},
        {"txn_date": "2026-08-05", "merchant": "Karthik UPI", "amount": 25000.0, "category": "Personal Transfer", "direction": "debit"},
        {"txn_date": "2026-08-10", "merchant": "Self Account", "amount": 5000.0, "category": "Own Account Transfer", "direction": "debit"},
        {"txn_date": "2026-08-15", "merchant": "Amazon Refund", "amount": 500.0, "category": "Refund", "direction": "credit"},
    ]
    df = pd.DataFrame(txns)
    m = compute_period_metrics(df, selected_month="2026-08", user_monthly_budget=2000.0)
    # Actual consumption is ONLY Swiggy: 500.0
    assert m["consumption_debit"] == 500.0
    assert m["personal_transfers"] == 25000.0
    assert m["own_account_transfers"] == 5000.0
    # Budget tracker uses 500.0 consumption against 2,000 budget (25% utilization, within budget)
    assert m["budget_tracker"]["consumption_spending"] == 500.0
    assert m["budget_tracker"]["utilization_pct"] == 25.0
    assert m["budget_tracker"]["status"] == "within_budget"


def test_category_insights_with_missing_months():
    """Verify category comparison and MoM logic gracefully handles gaps in statement history."""
    txns = [
        # February
        {"txn_date": "2026-02-10", "merchant": "Swiggy", "amount": 1000.0, "category": "Food", "direction": "debit"},
        # Gap in March (no txns)
        # April
        {"txn_date": "2026-04-12", "merchant": "Swiggy", "amount": 1500.0, "category": "Food", "direction": "debit"},
    ]
    df = pd.DataFrame(txns)
    m = compute_period_metrics(df, selected_month="2026-04", user_monthly_budget=3000.0)
    assert "2026-03" in m["missing_months"]
    # Comparison should jump over March gap to February
    assert m["category_insights"]["comparison_month"] == "2026-02"
    food_row = next(c for c in m["category_insights"]["categories"] if c["category"] == "Food")
    assert food_row["amount"] == 1500.0
    assert food_row["prev_amount"] == 1000.0
    assert food_row["mom_change"] == 500.0
    assert food_row["is_increased"] is True


def test_end_to_end_budget_guidance_after_mutation_isolated(client):
    """Verify live API summary budget tracker updates dynamically when transactions are added, corrected, or deleted."""
    # Register and login on isolated client
    reg = client.post("/api/auth/register", json={"username": "budget_user", "password": "Password123!"})
    token = client.post("/api/auth/login", json={"username": "budget_user", "password": "Password123!"}).get_json()["token"]

    # 1. Set budget to ₹5,000
    client.post("/api/transactions/budget", headers=_auth_headers(token), json={"monthly_income": 25000.0, "monthly_budget": 5000.0})

    # Initial check: no spend -> 0% utilization
    s0 = client.get("/api/transactions/summary", headers=_auth_headers(token)).get_json()
    assert s0["budget_tracker"]["consumption_spending"] == 0.0
    assert s0["budget_tracker"]["status"] == "within_budget"

    # 2. Add ₹4,500 Shopping -> 90% utilization (approaching limit)
    r1 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-09-05", "merchant": "Amazon India", "amount": 4500.0, "category": "Shopping", "direction": "debit"},
    )
    t1_id = r1.get_json()["id"]

    s1 = client.get("/api/transactions/summary?month=2026-09", headers=_auth_headers(token)).get_json()
    assert s1["budget_tracker"]["consumption_spending"] == 4500.0
    assert s1["budget_tracker"]["utilization_pct"] == 90.0
    assert s1["budget_tracker"]["status"] == "approaching_limit"
    assert s1["budget_tracker"]["remaining_budget"] == 500.0

    # 3. Add ₹1,000 Food -> 110% utilization (budget exceeded)
    r2 = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={"txn_date": "2026-09-15", "merchant": "Swiggy Delivery", "amount": 1000.0, "category": "Food", "direction": "debit"},
    )
    t2_id = r2.get_json()["id"]

    s2 = client.get("/api/transactions/summary?month=2026-09", headers=_auth_headers(token)).get_json()
    assert s2["budget_tracker"]["consumption_spending"] == 5500.0
    assert s2["budget_tracker"]["utilization_pct"] == 110.0
    assert s2["budget_tracker"]["status"] == "budget_exceeded"
    assert s2["budget_tracker"]["overrun_amount"] == 500.0

    # Verify spending guidance identifies Shopping & Food
    guidance = s2["spending_guidance"]
    assert guidance["is_over_budget"] is True
    assert guidance["amount_to_reduce"] >= 500.0
    assert any("Shopping" in s for s in guidance["suggestions"])

    # 4. Delete the ₹1,000 Food transaction -> returns to ₹4,500 (90%, approaching limit)
    client.delete(f"/api/transactions/{t2_id}", headers=_auth_headers(token))

    s3 = client.get("/api/transactions/summary?month=2026-09", headers=_auth_headers(token)).get_json()
    assert s3["budget_tracker"]["consumption_spending"] == 4500.0
    assert s3["budget_tracker"]["status"] == "approaching_limit"
    assert s3["budget_tracker"]["remaining_budget"] == 500.0


def test_multi_month_budget_guidance_does_not_compare_cumulative_spend_to_monthly_budget():
    """Verify that viewing multi-month or 'all' period evaluates the latest active month against monthly budget, avoiding false over-budget alerts from cumulative spending."""
    txns = [
        {"txn_date": "2026-05-10", "merchant": "Tuition", "amount": 60000.0, "category": "Education", "direction": "debit"},
        {"txn_date": "2026-06-15", "merchant": "Flight", "amount": 50000.0, "category": "Transport", "direction": "debit"},
        {"txn_date": "2026-07-20", "merchant": "Shopping", "amount": 60000.0, "category": "Shopping", "direction": "debit"},
        # Latest active month (September) has spending of 1,621 against 10,000 monthly budget
        {"txn_date": "2026-09-05", "merchant": "College Fee", "amount": 1085.0, "category": "Education", "direction": "debit"},
        {"txn_date": "2026-09-12", "merchant": "Swiggy", "amount": 402.0, "category": "Food", "direction": "debit"},
        {"txn_date": "2026-09-20", "merchant": "Kirana", "amount": 79.0, "category": "Groceries", "direction": "debit"},
        {"txn_date": "2026-09-25", "merchant": "Fuel", "amount": 55.0, "category": "Fuel", "direction": "debit"},
    ]
    df = pd.DataFrame(txns)
    m = compute_period_metrics(df, period="all", user_monthly_budget=10000.0)

    # All-time cumulative consumption is 171,621
    assert m["consumption_debit"] > 170000.0
    # But budget tracker evaluates September (1,621)
    assert m["budget_tracker"]["target_month"] == "2026-09"
    assert m["budget_tracker"]["status"] == "within_budget"
    assert m["budget_tracker"]["overrun_amount"] == 0.0

    # Spending guidance MUST NOT claim 160,000+ over budget
    guidance = m["spending_guidance"]
    assert guidance["is_over_budget"] is False
    assert guidance["amount_to_reduce"] == 0.0
    first_suggestion = guidance["suggestions"][0]
    assert "In latest active month (2026-09)" in first_suggestion
    assert "within your monthly budget" in first_suggestion
    assert "exceeded" not in first_suggestion


def test_zero_spending_reduction_coverage_not_applicable():
    """Verify that when consumption is within budget, required reduction is 0, coverage is 'Not applicable' (None), and status is 'No reduction required — within budget'."""
    cat_totals = {"Education": 1085.0, "Food": 402.32, "Groceries": 79.0, "Fuel": 55.0}
    guidance = compute_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=10000.0,
        consumption=1621.32,
        month_label="2026-09",
    )
    assert guidance["is_over_budget"] is False
    assert guidance["amount_to_reduce"] == 0.0
    assert guidance["required_reduction"] == 0.0
    assert guidance["combined_potential_savings"] == 0.0
    assert guidance["reduction_targets"] == []
    assert guidance["remaining_gap"] == 0.0
    # Must be None, NEVER misleading 100%
    assert guidance["savings_coverage_pct"] is None
    assert guidance["savings_coverage_label"] == "Not applicable"
    assert guidance["reduction_status"] == "No reduction required — within budget"
    assert any("within your monthly budget" in s for s in guidance["suggestions"])
    assert any("No reduction required — within budget" in s for s in guidance["suggestions"])


def test_zero_potential_savings_when_only_essential_spending_exceeds_budget():
    """Verify that when spending exceeds budget but consists only of protected essential expenses, potential savings is honest 0.0 with 0.0% coverage and transparent explanation."""
    # Healthcare 8k + Education 4k = 12k (all essential). Budget 10k -> 2k deficit.
    essential_cats = {"Healthcare": 8000.0, "Education": 4000.0}
    guidance = compute_spending_guidance(
        current_cat_totals=essential_cats,
        monthly_budget=10000.0,
        consumption=12000.0,
        month_label="2026-09",
    )
    assert guidance["is_over_budget"] is True
    assert guidance["required_reduction"] == 2000.0
    assert guidance["combined_potential_savings"] == 0.0
    assert guidance["reduction_targets"] == []
    assert guidance["remaining_gap"] == 2000.0
    assert guidance["savings_coverage_pct"] == 0.0
    assert guidance["savings_coverage_label"] == "0.0%"
    assert guidance["reduction_status"] == "Uncovered — no discretionary savings available"
    assert any("No discretionary category savings opportunities were identified" in s for s in guidance["suggestions"])


def test_non_zero_reduction_coverage_mathematics():
    """Verify valid mathematical calculation of savings coverage when discretionary reduction targets partially cover budget overrun."""
    # Discretionary: Shopping 10k (20% cut = 2k), Food 5k (20% cut = 1k). Essential: Groceries 5k.
    # Total consumption = 20k, Budget = 15k -> Overrun = 5k.
    # Potential savings = 2k + 1k = 3k.
    # Coverage = (3000 / 5000) * 100 = 60.0%.
    cats = {"Shopping": 10000.0, "Food": 5000.0, "Groceries": 5000.0}
    guidance = compute_spending_guidance(
        current_cat_totals=cats,
        monthly_budget=15000.0,
        consumption=20000.0,
        month_label="2026-09",
    )
    assert guidance["is_over_budget"] is True
    assert guidance["required_reduction"] == 5000.0
    assert guidance["combined_potential_savings"] == 3000.0
    assert guidance["remaining_gap"] == 2000.0
    assert guidance["savings_coverage_pct"] == 60.0
    assert guidance["savings_coverage_label"] == "60.0%"
    assert guidance["reduction_status"] == "Partially covered"
    assert len(guidance["reduction_targets"]) == 2


def test_estimated_savings_label_and_limitations_semantics():
    """Verify that estimated savings is labeled as 'Income Remaining After Tracked Consumption' with explicit limitations and exact formula."""
    txns = [
        {"txn_date": "2026-09-05", "merchant": "College Fee", "amount": 1085.0, "category": "Education", "direction": "debit"},
        {"txn_date": "2026-09-12", "merchant": "Swiggy", "amount": 402.32, "category": "Food", "direction": "debit"},
        {"txn_date": "2026-09-20", "merchant": "Friend P2P", "amount": 11705.0, "category": "Personal Transfer", "direction": "debit"},
    ]
    df = pd.DataFrame(txns)
    m = compute_period_metrics(
        df,
        selected_month="2026-09",
        user_monthly_income=40000.0,
        user_monthly_budget=10000.0,
    )
    # Tracked consumption is 1085 + 402.32 = 1487.32 (P2P excluded)
    assert m["consumption_debit"] == 1487.32
    assert m["personal_transfers"] == 11705.0
    # Income remaining after tracked consumption = 40000 - 1487.32 = 38512.68
    assert m["estimated_savings"] == pytest.approx(38512.68, abs=0.01)
    assert m["estimated_savings_label"] == "Income Remaining After Tracked Consumption"
    assert "user_monthly_income" in m["savings_formula"]
    assert "38,513" in m["savings_formula"]
    assert "tracked eligible consumption only" in m["savings_limitations"]
    assert "personal peer transfers" in m["savings_limitations"]

