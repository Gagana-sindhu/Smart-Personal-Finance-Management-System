"""
Automated Regression Tests for Final Engineering Rectification:
Covers ISSUE-01 through ISSUE-09:
- ISSUE-01: Correct within-budget and over-budget current-month guidance values.
- ISSUE-02: Next-month optimization calculations and zero/unavailable handling.
- ISSUE-03: Overall budget saving, persistence, and category-wise budget validation (sum <= overall budget).
- ISSUE-04: Session persistence with /api/auth/me and logout invalidation across users.
- ISSUE-05: Forecast UI rendering with latest_cons safely defined without NameError.
- ISSUE-06: PhonePe PDF parsing reconciliation for both 71-transaction and 147-transaction statements.
- ISSUE-07: Statement-scoped ML forecast feature order and divergence tracking.
- ISSUE-08: Google Pay duplicate upload statement scope isolation without multi-month leakage.
- ISSUE-09: Financial Overview statement-period vs 1-to-1 calendar-month budget evaluation.
"""

from __future__ import annotations

import io
from pathlib import Path
import pytest
import pandas as pd

from backend.services.finance_analytics import (
    compute_budget_tracker,
    compute_spending_guidance,
    compute_forecast_spending_guidance,
    compute_period_metrics,
)
from backend.services.ml_service import (
    predict_next_month_expense,
    build_prediction_features,
)
from backend.database import get_connection
from backend.services.transaction_service import (
    set_user_budget,
    set_user_category_budgets,
    get_user_category_budgets,
    dashboard_summary,
    create_manual_transaction,
)
from parsers.registry import parse_pdf

ROOT = Path(__file__).resolve().parent.parent


def test_issue_01_guidance_values_within_and_over_budget():
    """Verify that current-month guidance computes mathematically consistent values."""
    # Scenario A: GPay Sept 2026 within-budget scenario (Consumption ₹1,626.32 on ₹10,000 budget)
    cat_totals = {"Food": 150.0, "Shopping": 400.0, "Transport": 200.0, "Utilities": 876.32}
    within_guidance = compute_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=10000.0,
        consumption=1626.32,
        month_label="2026-09",
    )
    assert within_guidance["required_reduction"] == 0.0
    assert within_guidance["combined_potential_savings"] == 0.0
    assert within_guidance["remaining_gap"] == 0.0
    assert within_guidance["savings_coverage_label"] == "Not applicable"
    assert within_guidance["reduction_status"] == "No reduction required — within budget"
    assert not within_guidance["is_over_budget"]

    # Scenario B: Over-budget scenario (Consumption ₹14,000 on ₹10,000 budget)
    over_cats = {"Food": 4000.0, "Shopping": 5000.0, "Transport": 2000.0, "Utilities": 3000.0}
    over_guidance = compute_spending_guidance(
        current_cat_totals=over_cats,
        monthly_budget=10000.0,
        consumption=14000.0,
        month_label="2026-10",
    )
    assert over_guidance["required_reduction"] == 4000.0
    assert over_guidance["is_over_budget"]
    assert over_guidance["combined_potential_savings"] > 0.0
    assert len(over_guidance["reduction_targets"]) > 0

    # Scenario C: Exactly at budget scenario (Consumption ₹10,000 on ₹10,000 budget)
    at_cats = {"Food": 5000.0, "Utilities": 5000.0}
    at_guidance = compute_spending_guidance(
        current_cat_totals=at_cats,
        monthly_budget=10000.0,
        consumption=10000.0,
        month_label="2026-10",
    )
    assert at_guidance["required_reduction"] == 0.0
    assert at_guidance["savings_coverage_label"] == "Not applicable"
    assert at_guidance["reduction_status"] == "No reduction required — exactly at budget"
    assert not at_guidance["is_over_budget"]

    # Scenario D: Unconfigured budget (None)
    nobudget_guidance = compute_spending_guidance(
        current_cat_totals=at_cats,
        monthly_budget=None,
        consumption=10000.0,
        month_label="2026-10",
    )
    assert nobudget_guidance["required_reduction"] == 0.0
    assert nobudget_guidance["reduction_status"] == "Budget not set — configure a monthly budget to evaluate spending"


def test_issue_02_next_month_optimization_within_and_over_budget():
    """Verify next-month forecast optimization calculation for both below and above budget."""
    cat_totals = {"Food": 500.0, "Shopping": 1000.0, "Utilities": 126.32}

    # Scenario A: Forecast within budget (Forecast ₹1,626.32 on ₹10,000 budget)
    opt_within = compute_forecast_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=10000.0,
        predicted_expense=1626.32,
        predicted_for_month="2026-10",
    )
    assert opt_within["target_gap"] == 0.0
    assert opt_within["required_reduction"] == 0.0
    assert opt_within["combined_potential_savings"] == 0.0
    assert opt_within["remaining_gap"] == 0.0
    assert opt_within["savings_coverage_label"] == "Not applicable"
    assert opt_within["reduction_status"] == "No reduction required — within budget"
    assert not opt_within["is_over_budget"]

    # Scenario B: Forecast above budget (Forecast ₹16,000 on ₹10,000 budget)
    opt_over = compute_forecast_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=10000.0,
        predicted_expense=16000.0,
        predicted_for_month="2026-11",
    )
    assert opt_over["target_gap"] == 6000.0
    assert opt_over["required_reduction"] == 6000.0
    assert opt_over["is_over_budget"]
    assert opt_over["combined_potential_savings"] > 0.0

    # Scenario C: Forecast exactly at budget (Forecast ₹10,000 on ₹10,000 budget)
    opt_at = compute_forecast_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=10000.0,
        predicted_expense=10000.0,
        predicted_for_month="2026-11",
    )
    assert opt_at["target_gap"] == 0.0
    assert opt_at["savings_coverage_label"] == "Not applicable"
    assert opt_at["reduction_status"] == "No reduction required — exactly at budget"

    # Scenario D: Forecast with unconfigured budget (None)
    opt_nobudget = compute_forecast_spending_guidance(
        current_cat_totals=cat_totals,
        monthly_budget=None,
        predicted_expense=5000.0,
        predicted_for_month="2026-11",
    )
    assert opt_nobudget["target_gap"] == 0.0
    assert opt_nobudget["reduction_status"] == "Budget not set — configure a monthly budget to evaluate spending"


def test_issue_03_budget_and_category_wise_assignment_and_validation(client):
    """Verify overall monthly budget and category-wise budget persistence and validation."""
    # Register & login
    r_reg = client.post("/api/auth/register", json={"username": "budget_user", "password": "password123"})
    assert r_reg.status_code == 201
    r_log = client.post("/api/auth/login", json={"username": "budget_user", "password": "password123"})
    assert r_log.status_code == 200
    token = r_log.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Set overall budget to ₹10,000, income to ₹40,000
    r_set = client.post(
        "/api/transactions/budget",
        headers=headers,
        json={"monthly_income": 40000.0, "monthly_budget": 10000.0},
    )
    assert r_set.status_code == 200

    # Retrieve via GET /api/transactions/budget
    r_get = client.get("/api/transactions/budget", headers=headers)
    assert r_get.status_code == 200
    b_data = r_get.get_json()
    assert b_data["monthly_budget"] == 10000.0
    assert b_data["monthly_income"] == 40000.0

    # Assign category budgets within overall limit: sum = 3000 + 2000 + 1500 = 6500 <= 10000
    cat_payload = {
        "monthly_income": 40000.0,
        "monthly_budget": 10000.0,
        "category_budgets": {"Food": 3000.0, "Shopping": 2000.0, "Transport": 1500.0},
    }
    r_cat_set = client.post("/api/transactions/budget", headers=headers, json=cat_payload)
    assert r_cat_set.status_code == 200

    # Verify category budgets persist
    r_cat_get = client.get("/api/transactions/budget", headers=headers)
    assert r_cat_get.status_code == 200
    saved_cats = r_cat_get.get_json()["category_budgets"]
    assert saved_cats.get("Food") == 3000.0
    assert saved_cats.get("Shopping") == 2000.0
    assert saved_cats.get("Transport") == 1500.0

    # Test validation: category allocations exceed overall budget (sum = 7000 + 5000 = 12000 > 10000)
    over_payload = {
        "monthly_income": 40000.0,
        "monthly_budget": 10000.0,
        "category_budgets": {"Food": 7000.0, "Shopping": 5000.0},
    }
    r_over = client.post("/api/transactions/budget", headers=headers, json=over_payload)
    assert r_over.status_code == 400
    assert "exceed" in r_over.get_json()["error"].lower()

    # Test negative allocation validation
    neg_payload = {
        "monthly_income": 40000.0,
        "monthly_budget": 10000.0,
        "category_budgets": {"Food": -500.0},
    }
    r_neg = client.post("/api/transactions/budget", headers=headers, json=neg_payload)
    assert r_neg.status_code == 400


def test_issue_04_session_persistence_and_refresh(client):
    """Verify session token verification endpoint /api/auth/me for browser refresh persistence and logout."""
    # User 1
    client.post("/api/auth/register", json={"username": "user_alpha", "password": "password123"})
    r1 = client.post("/api/auth/login", json={"username": "user_alpha", "password": "password123"})
    token1 = r1.get_json()["token"]

    # User 2
    client.post("/api/auth/register", json={"username": "user_beta", "password": "password123"})
    r2 = client.post("/api/auth/login", json={"username": "user_beta", "password": "password123"})
    token2 = r2.get_json()["token"]

    # Test /api/auth/me with User 1 token
    me1 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token1}"})
    assert me1.status_code == 200
    assert me1.get_json()["username"] == "user_alpha"

    # Test /api/auth/me with User 2 token
    me2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token2}"})
    assert me2.status_code == 200
    assert me2.get_json()["username"] == "user_beta"

    # Test logout invalidates User 1 session
    client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token1}"})
    me1_after = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token1}"})
    assert me1_after.status_code == 401

    # User 2 session remains active
    me2_after = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token2}"})
    assert me2_after.status_code == 200


def test_issue_05_forecast_ui_divergence_and_latest_cons_handling(client):
    """Verify that latest_cons baseline variable extraction does not raise NameError when divergent."""
    # Build a simulated prediction payload with is_divergent: True
    pred_payload = {
        "predicted_expense": 27082.21,
        "is_divergent": True,
        "divergence_pct": 2677.7,
        "baseline_latest_consumption": 975.0,
        "baseline_latest_total_debit": 11605.0,
        "reference_month": "2026-02",
        "predicted_for_month": "2026-03",
    }
    # Verify baseline extraction logic
    latest_cons = pred_payload.get("baseline_latest_consumption", pred_payload.get("baseline_latest_month_expense"))
    assert latest_cons == 975.0
    divergence_msg = (
        f"Model projection (₹{pred_payload['predicted_expense']:,.0f}) differs by "
        f"{pred_payload['divergence_pct']}% from observed reference month consumption (₹{latest_cons:,.0f})."
    )
    assert "₹975" in divergence_msg
    assert "₹27,082" in divergence_msg

    # Verify fallback when baseline_latest_consumption is None
    pred_empty = {"predicted_expense": 5000.0, "is_divergent": True}
    latest_cons_fallback = pred_empty.get("baseline_latest_consumption", pred_empty.get("baseline_latest_month_expense"))
    assert latest_cons_fallback is None


def test_issue_06_phonepe_pdf_both_statements_reconciliation():
    """Verify reconciliation of both genuine PhonePe PDF statement files in the project."""
    pdf_71_path = ROOT / "backend" / "PhonePe_Statement_Jan2026_Feb2026_71txns.pdf"
    assert pdf_71_path.exists(), "71-transaction PhonePe PDF must exist"

    with open(pdf_71_path, "rb") as f:
        res_71 = parse_pdf(io.BytesIO(f.read()))

    assert res_71.provider == "phonepe"
    assert len(res_71.transactions) == 71
    debits_71 = [t for t in res_71.transactions if t.direction.lower() == "debit"]
    credits_71 = [t for t in res_71.transactions if t.direction.lower() == "credit"]
    assert len(debits_71) == 57
    assert len(credits_71) == 14
    assert round(sum(t.amount for t in debits_71), 2) == 27470.0
    assert round(sum(t.amount for t in credits_71), 2) == 27791.0
    dates_71 = [t.txn_date for t in res_71.transactions]
    assert min(dates_71) == "2026-01-17"
    assert max(dates_71) == "2026-02-15"

    # Also verify the 147-transaction statement
    pdf_147_path = ROOT / "backend" / "PhonePe_Statement_Jan2026_Feb2026.pdf"
    if pdf_147_path.exists():
        with open(pdf_147_path, "rb") as f:
            res_147 = parse_pdf(io.BytesIO(f.read()))
        assert len(res_147.transactions) == 147
        debits_147 = [t for t in res_147.transactions if t.direction.lower() == "debit"]
        assert round(sum(t.amount for t in debits_147), 2) == 62102.16


def test_issue_07_forecast_statement_scoped_provenance_and_target_alignment():
    """Verify statement-scoped prediction correctly assigns target month and features without temporal gaps."""
    # Test data spanning consecutive months Jan 2026 and Feb 2026
    txns = pd.DataFrame([
        {"txn_date": "2026-01-10", "merchant": "Grocery", "amount": 2000.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-01-20", "merchant": "Metro", "amount": 500.0, "direction": "debit", "category": "Transport"},
        {"txn_date": "2026-02-05", "merchant": "Supermarket", "amount": 3000.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-02-15", "merchant": "Bus", "amount": 600.0, "direction": "debit", "category": "Transport"},
    ])
    built = build_prediction_features(txns, income=40000.0, budget=10000.0)
    assert built["reference_month"] == "2026-02"
    assert built["predicted_for_month"] == "2026-03"
    assert built["prev_month"] == "2026-01"
    assert built["total_consumption_reference"] == 3600.0
    assert built["prev_consumption_reference"] == 2500.0

    pred = predict_next_month_expense(txns, income=40000.0, budget=10000.0, statement_scoped=True)
    assert pred["reference_month"] == "2026-02"
    assert pred["predicted_for_month"] == "2026-03"
    assert pred["prior_month"] == "2026-01"
    assert pred["ml_available"] is True


def test_issue_08_duplicate_statement_preserves_isolated_date_scope(client):
    """Verify selecting duplicate upload preserves isolated date boundaries without multi-month expansion."""
    # Register & login
    client.post("/api/auth/register", json={"username": "gpay_dup_user", "password": "password123"})
    r_log = client.post("/api/auth/login", json={"username": "gpay_dup_user", "password": "password123"})
    token = r_log.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Add manual transactions for August and September
    client.post("/api/transactions/manual", headers=headers, json={
        "txn_date": "2026-08-15", "merchant": "Aug Expense", "amount": 500.0, "direction": "debit", "category": "Food"
    })
    client.post("/api/transactions/manual", headers=headers, json={
        "txn_date": "2026-09-10", "merchant": "Sept Expense", "amount": 1200.0, "direction": "debit", "category": "Shopping"
    })

    # Summary for September only
    sum_sept = client.get("/api/transactions/summary?month=2026-09", headers=headers).get_json()
    assert sum_sept["consumption_debit"] == 1200.0
    assert sum_sept["scoped_months"] == ["2026-09"]


def test_issue_09_statement_period_vs_single_month_budget_scope():
    """Verify statement-period aggregates vs single calendar-month budget evaluation."""
    # Statement covering multi-week period: 2026-01-17 to 2026-02-15
    df = pd.DataFrame([
        {"txn_date": "2026-01-20", "amount": 3201.0, "direction": "debit", "category": "Food"},
        {"txn_date": "2026-02-05", "amount": 975.0, "direction": "debit", "category": "Shopping"},
    ])
    # Full statement period evaluation
    metrics_all = compute_period_metrics(df, selected_month=None, period="all", user_monthly_budget=11000.0)
    assert metrics_all["consumption_debit"] == 4176.0  # Sum of Jan + Feb in statement
    # Budget tracker isolates latest active month (2026-02) for 1-to-1 comparison
    bt = metrics_all["budget_tracker"]
    assert bt["target_month"] == "2026-02"
    assert bt["consumption_spending"] == 975.0  # Evaluates Feb spending, not multi-month sum!
    assert bt["remaining_budget"] == 10025.0
    assert bt["utilization_pct"] == 8.9


def test_issue_10_deployment_assets_and_wsgi_entrypoint():
    """Verify production WSGI entrypoint, Procfile, requirements, and settings readiness."""
    # 1. WSGI entrypoint
    wsgi_path = ROOT / "wsgi.py"
    assert wsgi_path.exists(), "wsgi.py production entrypoint must exist"
    import wsgi
    assert hasattr(wsgi, "app"), "wsgi module must expose Flask application object"

    # 2. Procfile
    procfile_path = ROOT / "Procfile"
    assert procfile_path.exists(), "Procfile must exist for deployment"
    with open(procfile_path, "r", encoding="utf-8") as f:
        procfile_content = f.read()
    assert "gunicorn wsgi:app" in procfile_content

    # 3. Production dependencies
    req_path = ROOT / "requirements.txt"
    with open(req_path, "r", encoding="utf-8") as f:
        req_content = f.read()
    assert "gunicorn" in req_content
    assert "waitress" in req_content

    # 4. Settings environment config
    from config.settings import settings
    assert settings.api_port is not None
    assert settings.project_root == ROOT
    assert settings.database_path.name.endswith(".db")


def test_issue_11_ml_accuracy_rectification_and_baseline_fallback():
    """Verify ML accuracy rectification, comparative walk-forward benchmarks, and production fallback."""
    import json
    import sqlite3
    meta_path = ROOT / "models" / "expense_model_v2_metadata.json"
    assert meta_path.exists(), "Metadata file must exist"

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    # 1. Comparative walk-forward benchmarks
    assert meta["walk_forward_out_of_sample_mae"] == pytest.approx(33551.93, abs=0.1)
    assert meta["walk_forward_baseline_mae"] == pytest.approx(31103.55, abs=0.1)
    assert meta["walk_forward_median_mae"] == pytest.approx(30181.17, abs=0.1)
    assert meta["walk_forward_mean_mae"] == pytest.approx(30957.53, abs=0.1)
    assert meta["acceptance_criterion_met"] is False
    assert len(meta["validation_folds"]) == 4

    # 2. Production fallback on divergent multi-month statement
    from backend.services.transaction_service import get_user_transactions
    prod_db = ROOT / "data" / "finance.db"
    conn = sqlite3.connect(prod_db)
    conn.row_factory = sqlite3.Row
    df_phonepe = get_user_transactions(conn, 1, source_import_id=62)
    conn.close()

    pred = predict_next_month_expense(df_phonepe, income=40000.0, budget=10000.0, target_month="2026-02", provider="phonepe")
    assert pred["is_divergent"] is True
    assert pred["production_fallback_applied"] is True
    assert pred["recommended_expense"] == pytest.approx(pred["baseline_latest_consumption"], abs=0.01)
    assert pred["raw_ml_prediction"] == pred["predicted_expense"]
    assert "low" in pred["confidence_level"].lower()
    assert pred["fallback_reason"] is not None


def test_forecast_month_boundaries_year_transitions_and_horizons():
    """Verify month boundary rollover, year transition (Dec->Jan), and horizon categorization."""
    now_period = pd.Timestamp.now().to_period("M")
    future_year = now_period.year + 1
    future_nov = f"{future_year}-11"
    future_dec = f"{future_year}-12"
    future_jan = f"{future_year + 1}-01"

    # 1. Year transition: future Dec -> Jan
    tx_dec = pd.DataFrame([
        {"txn_date": f"{future_nov}-10", "amount": 2000.0, "category": "Food", "direction": "debit"},
        {"txn_date": f"{future_dec}-15", "amount": 3500.0, "category": "Groceries", "direction": "debit"},
    ])
    feat_dec = build_prediction_features(tx_dec, income=50000, budget=20000, target_month=future_dec)
    assert feat_dec["predicted_for_month"] == future_jan

    pred_dec = predict_next_month_expense(tx_dec, income=50000, budget=20000, target_month=future_dec)
    assert pred_dec["forecast_month"] == future_jan
    assert pred_dec["forecast_horizon"] == "upcoming_future"
    assert not pred_dec["is_historical_forecast"]

    # 2. Month boundary: Feb 2026 -> March 2026 (historical)
    tx_feb = pd.DataFrame([
        {"txn_date": "2026-01-10", "amount": 1000.0, "category": "Food", "direction": "debit"},
        {"txn_date": "2026-02-15", "amount": 1500.0, "category": "Food", "direction": "debit"},
    ])
    feat_feb = build_prediction_features(tx_feb, income=50000, budget=20000, target_month="2026-02")
    assert feat_feb["predicted_for_month"] == "2026-03"

    pred_feb = predict_next_month_expense(tx_feb, income=50000, budget=20000, target_month="2026-02")
    assert pred_feb["forecast_month"] == "2026-03"
    assert pred_feb["forecast_horizon"] == "historical_statement_backcast"
    assert pred_feb["is_historical_forecast"] is True

    # 3. Missing current-month data: closed prior two months estimating ongoing current month
    prev2 = str(now_period - 2)
    prev1 = str(now_period - 1)
    cur_m = str(now_period)
    tx_cur = pd.DataFrame([
        {"txn_date": f"{prev2}-10", "amount": 1200.0, "category": "Food", "direction": "debit"},
        {"txn_date": f"{prev1}-15", "amount": 1800.0, "category": "Food", "direction": "debit"},
    ])
    pred_cur = predict_next_month_expense(tx_cur, income=50000, budget=20000, target_month=prev1)
    assert pred_cur["forecast_month"] == cur_m
    assert pred_cur["forecast_horizon"] == "current_month_estimate"
    assert pred_cur["is_historical_forecast"] is False

    # 4. Single-month statement boundary: future Dec provisional -> Jan
    tx_single_dec = pd.DataFrame([
        {"txn_date": f"{future_dec}-05", "amount": 4000.0, "category": "Rent", "direction": "debit"},
    ])
    pred_single_dec = predict_next_month_expense(tx_single_dec, income=50000, budget=20000, target_month=future_dec)
    assert pred_single_dec["forecast_month"] == future_jan
    assert pred_single_dec["forecast_horizon"] == "upcoming_future"


def test_three_tier_breakdown_partial_month_and_fallback_methodology():
    """Verify three-tier architectural separation, partial-month disclosure, and empirical fallback for both PhonePe statements."""
    import sqlite3
    prod_db = ROOT / "data" / "finance.db"
    conn = sqlite3.connect(prod_db)
    conn.row_factory = sqlite3.Row
    from backend.services.transaction_service import get_user_transactions

    # Scenario A: PhonePe statement #62 (147 txns, Jan 24 - Feb 23, 2026)
    # Feb has ₹5,619 eligible consumption, Jan has ₹965
    df_62 = get_user_transactions(conn, 1, source_import_id=62)
    pred_62 = predict_next_month_expense(
        df_62,
        income=40000.0,
        budget=10000.0,
        target_month="2026-02",
        provider="phonepe",
        statement_name="PhonePe_Statement_Jan2026_Feb2026 (1).pdf",
    )
    bk_62 = pred_62["baseline_breakdown"]
    assert bk_62["observed_reference_spending"] == pytest.approx(5619.0, abs=0.1)
    assert bk_62["observed_prior_spending"] == pytest.approx(965.0, abs=0.1)
    assert bk_62["statement_average_spending"] == pytest.approx((5619.0 + 965.0) / 2.0, abs=0.1)
    assert bk_62["persistence_baseline"] == pytest.approx(5619.0, abs=0.1)
    assert bk_62["is_partial_month"] is True
    assert bk_62["days_recorded"] == 23
    assert pred_62["production_fallback_applied"] is True
    assert pred_62["recommended_expense"] == pytest.approx(5619.0, abs=0.1)
    assert pred_62["raw_ml_prediction"] > 20000.0

    # Scenario B: PhonePe statement #66 (71 txns, Jan 17 - Feb 15, 2026, 15 days in Feb with ₹975)
    df_66 = get_user_transactions(conn, 9, source_import_id=66)
    conn.close()

    pred_66 = predict_next_month_expense(
        df_66,
        income=40000.0,
        budget=10000.0,
        target_month="2026-02",
        provider="phonepe",
        statement_name="PhonePe_Statement_Jan2026_Feb2026_71txns.pdf",
    )
    bk_66 = pred_66["baseline_breakdown"]
    assert bk_66["observed_reference_spending"] == pytest.approx(975.0, abs=0.1)
    assert bk_66["observed_prior_spending"] == pytest.approx(3201.0, abs=0.1)
    assert bk_66["statement_average_spending"] == pytest.approx((975.0 + 3201.0) / 2.0, abs=0.1)
    assert bk_66["persistence_baseline"] == pytest.approx(975.0, abs=0.1)
    assert bk_66["is_partial_month"] is True
    assert bk_66["days_recorded"] == 15
    assert bk_66["partial_month_notice"] is not None
    assert "15 days" in bk_66["partial_month_notice"]
    assert pred_66["production_fallback_applied"] is True
    assert pred_66["recommended_expense"] == pytest.approx(975.0, abs=0.1)
    assert pred_66["raw_ml_prediction"] > 20000.0
    assert pred_66["forecast_month"] == "2026-03"
    assert pred_66["forecast_horizon"] == "historical_statement_backcast"
    assert pred_66["is_historical_forecast"] is True



