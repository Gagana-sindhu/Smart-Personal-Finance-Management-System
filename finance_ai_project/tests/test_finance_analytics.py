from __future__ import annotations

import pandas as pd

from backend.services.finance_analytics import compute_period_metrics
from backend.services.ml_service import (
    MIN_MONTHS_FOR_ML_PREDICTION,
    PredictionError,
    build_prediction_features,
)


def _rows(items: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(items)


def test_one_month_aggregation():
    df = _rows(
        [
            {
                "txn_date": "2025-08-05",
                "amount": 100.0,
                "direction": "debit",
                "category": "Food",
            },
            {
                "txn_date": "2025-08-20",
                "amount": 50.0,
                "direction": "credit",
                "category": "Uncategorized",
            },
        ]
    )
    all_m = compute_period_metrics(df)
    assert all_m["available_months"] == ["2025-08"]
    assert all_m["month_count"] == 1
    assert all_m["date_range"]["start"] == "2025-08-05"
    assert all_m["total_debit"] == 100.0
    assert all_m["total_credit"] == 50.0
    assert all_m["estimated_savings"] is None

    month = compute_period_metrics(
        df, selected_month="2025-08", user_monthly_income=1000, user_monthly_budget=80
    )
    assert month["consumption_debit"] == 100.0
    assert month["estimated_savings"] == 900.0
    assert month["budget_risk"] == "high"
    assert month["net_cash_flow"] == -50.0


def test_three_and_six_month_chronological_totals():
    rows = []
    for month, debit in [
        ("2025-01", 10),
        ("2025-02", 20),
        ("2025-03", 30),
        ("2025-04", 40),
        ("2025-05", 50),
        ("2025-06", 60),
    ]:
        rows.append(
            {
                "txn_date": f"{month}-10",
                "amount": float(debit),
                "direction": "debit",
                "category": "Food",
            }
        )
    df = _rows(rows)
    three = compute_period_metrics(_rows(rows[:3]))
    assert three["available_months"] == ["2025-01", "2025-02", "2025-03"]
    assert [b["consumption_debit"] for b in three["monthly_breakdown"]] == [10, 20, 30]
    assert three["consumption_debit"] == 60.0
    assert three["estimated_savings"] is None

    six = compute_period_metrics(df, user_monthly_income=1000, user_monthly_budget=100)
    assert six["month_count"] == 6
    assert list(six["monthly_trend"].keys()) == [
        "2025-01",
        "2025-02",
        "2025-03",
        "2025-04",
        "2025-05",
        "2025-06",
    ]
    assert six["consumption_debit"] == 210.0
    assert six["estimated_savings"] is None
    assert six["budget_risk"] is None

    may = compute_period_metrics(
        df, selected_month="2025-05", user_monthly_income=1000, user_monthly_budget=100
    )
    assert may["consumption_debit"] == 50.0
    assert may["estimated_savings"] == 950.0
    assert may["budget_risk"] == "low"


def test_year_crossing_and_missing_months():
    df = _rows(
        [
            {
                "txn_date": "2025-12-31",
                "amount": 5,
                "direction": "debit",
                "category": "Food",
            },
            {
                "txn_date": "2026-02-01",
                "amount": 7,
                "direction": "debit",
                "category": "Food",
            },
        ]
    )
    m = compute_period_metrics(df)
    assert m["available_months"] == ["2025-12", "2026-02"]
    assert m["missing_months"] == ["2026-01"]
    assert m["calendar_span_months"] == ["2025-12", "2026-01", "2026-02"]


def test_personal_transfer_excluded_from_consumption():
    df = _rows(
        [
            {
                "txn_date": "2025-08-01",
                "amount": 200,
                "direction": "debit",
                "category": "Personal Transfer",
            },
            {
                "txn_date": "2025-08-02",
                "amount": 30,
                "direction": "debit",
                "category": "Food",
            },
        ]
    )
    m = compute_period_metrics(df, selected_month="2025-08")
    assert m["total_debit"] == 230.0
    assert m["consumption_debit"] == 30.0


def test_prediction_needs_two_months_and_next_calendar_month():
    one = _rows(
        [
            {
                "txn_date": "2025-08-01",
                "amount": 100,
                "direction": "debit",
                "category": "Food",
            }
        ]
    )
    try:
        build_prediction_features(one, income=50000, budget=20000)
        assert False, "expected PredictionError"
    except PredictionError as exc:
        assert str(MIN_MONTHS_FOR_ML_PREDICTION) in str(exc)

    two = _rows(
        [
            {
                "txn_date": "2025-08-01",
                "amount": 100,
                "direction": "debit",
                "category": "Food",
            },
            {
                "txn_date": "2025-09-01",
                "amount": 80,
                "direction": "debit",
                "category": "Transport",
            },
        ]
    )
    built = build_prediction_features(two, income=50000, budget=20000)
    assert built["reference_month"] == "2025-09"
    assert built["predicted_for_month"] == "2025-10"
    assert built["features"]["Food"] == 80.0 or built["features"]["Transport"] == 80.0
    assert built["features"]["prev_expense"] == 100.0
    assert built["features"]["Month_num"] == 9
    assert built["features"]["Food"] == 0.0
    assert built["features"]["Transport"] == 80.0
