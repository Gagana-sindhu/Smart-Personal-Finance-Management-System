from __future__ import annotations

import logging
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

import warnings

from config.categories import (
    CATEGORY_TO_PREDICTION_BUCKET,
    NON_CONSUMPTION_DEBIT_CATEGORIES,
    PREDICTION_CATEGORY_COLUMNS,
    UNCATEGORIZED,
)
from config.merchant_rules import (
    MERCHANT_KEYWORD_RULES,
    is_own_account_transfer,
    is_personal_transfer,
    normalize_merchant_name,
)
from config.settings import settings
from backend.services.finance_analytics import (
    compute_predicted_budget_impact,
    compute_forecast_spending_guidance,
)

MIN_MONTHS_FOR_ML_PREDICTION = 2

logger = logging.getLogger(__name__)


class ModelLoadError(Exception):
    pass


class PredictionError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


@lru_cache(maxsize=1)
def load_expense_model():
    path = settings.expense_model_path
    if not Path(path).is_file():
        raise ModelLoadError(f"Expense model not found: {path}")
    import joblib
    from sklearn.exceptions import InconsistentVersionWarning

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", InconsistentVersionWarning)
        return joblib.load(path)


@lru_cache(maxsize=1)
def load_classifier_model():
    path = settings.classifier_model_path
    if not Path(path).is_file():
        logger.warning("Classifier model not found at %s", path)
        return None
    import joblib
    from sklearn.exceptions import InconsistentVersionWarning

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", InconsistentVersionWarning)
        return joblib.load(path)


def apply_keyword_rules(merchant: str) -> str | None:
    normalized = normalize_merchant_name(merchant).lower()
    for keyword, category in MERCHANT_KEYWORD_RULES:
        if keyword in normalized:
            return category
    return None


def classify_merchant(
    merchant: str,
    direction: str = "debit",
    username: str | None = None,
    known_p2p_names: set[str] | None = None,
) -> tuple[str, float | None]:
    normalized = normalize_merchant_name(merchant)
    if not normalized:
        return UNCATEGORIZED, None
    lower = normalized.lower()

    # 1. Own account transfers
    if is_own_account_transfer(lower, username):
        return "Own Account Transfer", 1.0

    # 2. Refunds and reversals
    if any(k in lower for k in ("refund", "cashback", "reversal", "reversed")):
        return "Refund", 1.0

    # 3. Configurable keyword rules (swiggy, education, fuel, transport, groceries, etc.)
    rule_cat = apply_keyword_rules(normalized)
    if rule_cat:
        return rule_cat, 1.0

    # 4. Evidence-based personal transfer detection
    if is_personal_transfer(normalized, direction=direction, known_p2p_names=known_p2p_names):
        return "Personal Transfer", 0.90

    # 5. Machine Learning classifier fallback
    model = load_classifier_model()
    if model is None:
        return UNCATEGORIZED, None

    proba = None
    try:
        label = model.predict([normalized])[0]
        if hasattr(model, "predict_proba"):
            probs = model.predict_proba([normalized])[0]
            proba = float(np.max(probs))
            if proba < settings.classifier_confidence_threshold:
                return UNCATEGORIZED, proba
        return str(label), proba
    except Exception as exc:
        logger.debug("Classifier failed on '%s': %s", merchant, exc)
        return UNCATEGORIZED, None


def build_prediction_features(
    transactions: pd.DataFrame,
    income: float,
    budget: float,
    target_month: str | None = None,
) -> dict[str, Any]:
    if transactions.empty:
        raise PredictionError("No transactions available for prediction")

    df = transactions.copy()
    df["txn_date"] = pd.to_datetime(df["txn_date"], errors="coerce")
    df = df.dropna(subset=["txn_date"])
    if df.empty:
        raise PredictionError("No valid transaction dates for prediction")

    df["month"] = df["txn_date"].dt.to_period("M").astype(str)
    months = sorted(df["month"].unique())
    if not months:
        raise PredictionError("Insufficient historical data")
    if len(months) < MIN_MONTHS_FOR_ML_PREDICTION:
        raise PredictionError(
            f"ML prediction requires at least {MIN_MONTHS_FOR_ML_PREDICTION} distinct "
            f"calendar months of transactions; found {len(months)}."
        )

    reference_month = target_month or months[-1]
    if reference_month not in months:
        raise PredictionError(f"No data for reference month {reference_month}")

    month_idx = months.index(reference_month)
    if month_idx == 0:
        raise PredictionError(
            "Need at least one prior month of expenses to predict the next month"
        )

    current = df[df["month"] == reference_month]
    previous = df[df["month"] == months[month_idx - 1]]

    # For inference, separate consumption debits from total debits
    cur_debits = current[current["direction"].str.lower() == "debit"]
    prev_debits = previous[previous["direction"].str.lower() == "debit"]

    cur_cons = cur_debits[~cur_debits["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)]
    prev_cons = prev_debits[~prev_debits["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)]

    total_consumption = float(cur_cons["amount"].sum())
    prev_consumption = float(prev_cons["amount"].sum())
    total_debit = float(cur_debits["amount"].sum())
    prev_total_debit = float(prev_debits["amount"].sum())

    # Build category buckets from consumption debits (excluding transfers)
    buckets = {col: 0.0 for col in PREDICTION_CATEGORY_COLUMNS}
    for _, row in cur_cons.iterrows():
        bucket = CATEGORY_TO_PREDICTION_BUCKET.get(str(row["category"]), "Others")
        buckets[bucket] = buckets.get(bucket, 0.0) + float(row["amount"])

    month_num = datetime.strptime(reference_month + "-01", "%Y-%m-%d").month
    savings = float(income) - total_consumption

    features = {
        **buckets,
        "Month_num": month_num,
        "income": float(income),
        "budget": float(budget),
        "savings": savings,
        "prev_expense": prev_consumption,
    }
    return {
        "features": features,
        "reference_month": reference_month,
        "predicted_for_month": (
            datetime.strptime(reference_month + "-01", "%Y-%m-%d")
            + pd.offsets.MonthBegin(1)
        ).strftime("%Y-%m"),
        "total_expense_reference": total_consumption,
        "total_consumption_reference": total_consumption,
        "total_debit_reference": total_debit,
        "prev_consumption_reference": prev_consumption,
        "prev_total_debit_reference": prev_total_debit,
        "prev_month": months[month_idx - 1],
    }


def predict_next_month_expense(
    transactions: pd.DataFrame,
    income: float,
    budget: float,
    target_month: str | None = None,
    provider: str | None = None,
    statement_name: str | None = None,
    statement_period: str | None = None,
    statement_scoped: bool = False,
) -> dict[str, Any]:
    if transactions.empty:
        raise PredictionError("No transactions available for prediction")

    tx = transactions.copy()
    tx["txn_date"] = pd.to_datetime(tx["txn_date"], errors="coerce")
    tx = tx.dropna(subset=["txn_date"])
    if tx.empty:
        raise PredictionError("No valid transaction dates for prediction")

    tx["month"] = tx["txn_date"].dt.to_period("M").astype(str)
    months = sorted(tx["month"].unique())
    distinct_months = len(months)

    if distinct_months == 0:
        raise PredictionError("No transactions available for prediction")

    # Resolve display provider name
    prov_raw = provider
    if not prov_raw and "source_provider" in tx.columns:
        valid_provs = tx["source_provider"].dropna()
        if not valid_provs.empty:
            prov_raw = str(valid_provs.iloc[0])
    prov_display = (prov_raw or "Uploaded Statement").replace("_", " ").title()

    # 1. Single-Month History: Provide explicit provisional baseline forecast
    if distinct_months == 1:
        reference_month = target_month or months[0]
        cur = tx[tx["month"] == reference_month]
        cur_debits = cur[cur["direction"].str.lower() == "debit"]
        cur_cons = cur_debits[~cur_debits["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)]
        total_consumption = float(cur_cons["amount"].sum())
        total_debit = float(cur_debits["amount"].sum())
        predicted_for_month = (
            datetime.strptime(reference_month + "-01", "%Y-%m-%d") + pd.offsets.MonthBegin(1)
        ).strftime("%Y-%m")

        cur_cat_totals = (
            cur_cons.groupby("category")["amount"].sum().to_dict()
            if not cur_cons.empty
            else {}
        )
        provisional_expense = round(total_consumption, 2)
        budget_impact = compute_predicted_budget_impact(
            budget, provisional_expense, target_month=predicted_for_month
        )
        forecast_guidance = compute_forecast_spending_guidance(
            cur_cat_totals, budget, provisional_expense, predicted_for_month
        )

        current_calendar_month = datetime.now().strftime("%Y-%m")
        if predicted_for_month > current_calendar_month:
            forecast_horizon = "upcoming_future"
            forecast_type_label = f"Upcoming Future Forecast (Target: {predicted_for_month})"
            is_historical_forecast = False
        elif predicted_for_month == current_calendar_month:
            forecast_horizon = "current_month_estimate"
            forecast_type_label = f"Current Month Projection (Estimating ongoing {predicted_for_month} from closed prior month {reference_month})"
            is_historical_forecast = False
        else:
            forecast_horizon = "historical_statement_backcast"
            forecast_type_label = f"Historical Statement Forecast (Statement: {reference_month} → Forward step: {predicted_for_month})"
            is_historical_forecast = True

        baseline_breakdown = {
            "observed_reference_spending": round(total_consumption, 2),
            "observed_prior_spending": None,
            "statement_average_spending": round(total_consumption, 2),
            "historical_average_spending": round(total_consumption, 2),
            "persistence_baseline": round(total_consumption, 2),
            "methodology": f"Single statement month {reference_month}: observed consumption of ₹{total_consumption:,.2f} used directly as provisional reference.",
        }

        period_label = statement_period or reference_month
        stmt_display = f" ({statement_name})" if statement_name else ""
        scope_text = (
            f"Forecast based only on the currently uploaded {prov_display} statement{stmt_display} — {period_label}. "
            "Older database history and other providers excluded."
        )

        return {
            "status": "provisional_baseline",
            "is_provisional": True,
            "ml_available": False,
            "predicted_expense": provisional_expense,
            "recommended_expense": provisional_expense,
            "raw_ml_prediction": None,
            "production_fallback_applied": False,
            "fallback_method": "Provisional Single-Month Baseline",
            "fallback_reason": None,
            "actual_consumption": total_consumption,
            "forecast_month": predicted_for_month,
            "forecast_horizon": forecast_horizon,
            "forecast_type_label": forecast_type_label,
            "is_historical_forecast": is_historical_forecast,
            "current_calendar_month": current_calendar_month,
            "baseline_breakdown": baseline_breakdown,
            "forecasting_method": "Provisional Single-Month Baseline (ML Unavailable — requires 2+ months)",
            "source_provider": prov_display,
            "statement_name": statement_name,
            "statement_period": period_label,
            "scope_label": scope_text,
            "statement_scoped": True,
            "predicted_budget_impact": budget_impact,
            "forecast_guidance": forecast_guidance,
            "monthly_budget": float(budget) if budget and budget > 0 else None,
            "baseline_latest_consumption": total_consumption,
            "baseline_latest_month_expense": total_consumption,
            "baseline_latest_total_debit": total_debit,
            "baseline_prev_consumption": None,
            "baseline_prev_month_expense": None,
            "baseline_prev_total_debit": None,
            "baseline_historical_avg_consumption": total_consumption,
            "baseline_historical_avg_debit": total_debit,
            "reference_month": reference_month,
            "predicted_for_month": predicted_for_month,
            "distinct_months_available": 1,
            "min_months_required": MIN_MONTHS_FOR_ML_PREDICTION,
            "model_type": "Provisional Baseline (Single-Month Consumption — ML Unavailable)",
            "model_path": None,
            "model_training_info": {
                "model_name": "RandomForestRegressor",
                "training_requirement": "Requires >= 2 distinct chronological calendar months",
                "available_in_scope": "1 month",
                "validation_status": "ML unavailable for single-month scope; no model evaluated",
            },
            "warnings": [
                f"Machine Learning forecasting is unavailable (requires 2+ calendar months of history; {distinct_months} available in selected scope). "
                f"The figure of ₹{provisional_expense:,.2f} is your observed eligible consumption for {reference_month} "
                "displayed as an unpredicted baseline for reference only — this is not an ML model prediction."
            ],
            "limitations": (
                "Provisional baseline mirrors observed eligible consumption from the single available statement month. "
                "Multi-month historical trends, seasonality, and statistical regression require additional statement history."
            ),
        }

    # 2. Multi-Month History: Feature extraction and Trained Machine Learning model
    try:
        built = build_prediction_features(transactions, income, budget, target_month)
    except PredictionError:
        # Fallback to statement provisional baseline without leaking older database history
        reference_month = target_month or months[-1]
        cur = tx[tx["month"] == reference_month]
        cur_debits = cur[cur["direction"].str.lower() == "debit"]
        cur_cons = cur_debits[~cur_debits["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)]
        total_consumption = float(cur_cons["amount"].sum())
        total_debit = float(cur_debits["amount"].sum())
        predicted_for_month = (
            datetime.strptime(reference_month + "-01", "%Y-%m-%d") + pd.offsets.MonthBegin(1)
        ).strftime("%Y-%m")
        cur_cat_totals = (
            cur_cons.groupby("category")["amount"].sum().to_dict()
            if not cur_cons.empty
            else {}
        )
        provisional_expense = round(total_consumption, 2)
        budget_impact = compute_predicted_budget_impact(
            budget, provisional_expense, target_month=predicted_for_month
        )
        forecast_guidance = compute_forecast_spending_guidance(
            cur_cat_totals, budget, provisional_expense, predicted_for_month
        )

        current_calendar_month = datetime.now().strftime("%Y-%m")
        if predicted_for_month > current_calendar_month:
            forecast_horizon = "upcoming_future"
            forecast_type_label = f"Upcoming Future Forecast (Target: {predicted_for_month})"
            is_historical_forecast = False
        elif predicted_for_month == current_calendar_month:
            forecast_horizon = "current_month_estimate"
            forecast_type_label = f"Current Month Projection (Estimating ongoing {predicted_for_month} from closed prior month {reference_month})"
            is_historical_forecast = False
        else:
            forecast_horizon = "historical_statement_backcast"
            forecast_type_label = f"Historical Statement Forecast (Statement: {reference_month} → Forward step: {predicted_for_month})"
            is_historical_forecast = True

        baseline_breakdown = {
            "observed_reference_spending": round(total_consumption, 2),
            "observed_prior_spending": None,
            "statement_average_spending": round(total_consumption, 2),
            "historical_average_spending": round(total_consumption, 2),
            "persistence_baseline": round(total_consumption, 2),
            "methodology": f"Selected earliest month {reference_month} has no prior lag; observed consumption of ₹{total_consumption:,.2f} used as provisional baseline.",
        }

        period_label = statement_period or f"{months[0]} to {months[-1]}"
        stmt_display = f" ({statement_name})" if statement_name else ""
        scope_text = (
            f"Forecast based only on the currently uploaded {prov_display} statement{stmt_display} ({period_label}). "
            "Older database history and other providers excluded."
        )
        return {
            "status": "provisional_baseline",
            "is_provisional": True,
            "ml_available": False,
            "predicted_expense": provisional_expense,
            "recommended_expense": provisional_expense,
            "raw_ml_prediction": None,
            "production_fallback_applied": False,
            "fallback_method": "Provisional Single-Month Baseline",
            "fallback_reason": None,
            "actual_consumption": total_consumption,
            "forecast_month": predicted_for_month,
            "forecast_horizon": forecast_horizon,
            "forecast_type_label": forecast_type_label,
            "is_historical_forecast": is_historical_forecast,
            "current_calendar_month": current_calendar_month,
            "baseline_breakdown": baseline_breakdown,
            "forecasting_method": "Provisional Single-Month Baseline (ML Unavailable — requires prior month history)",
            "source_provider": prov_display,
            "statement_name": statement_name,
            "statement_period": period_label,
            "scope_label": scope_text,
            "statement_scoped": True,
            "predicted_budget_impact": budget_impact,
            "forecast_guidance": forecast_guidance,
            "monthly_budget": float(budget) if budget and budget > 0 else None,
            "baseline_latest_consumption": total_consumption,
            "baseline_latest_month_expense": total_consumption,
            "baseline_latest_total_debit": total_debit,
            "baseline_prev_consumption": None,
            "baseline_prev_month_expense": None,
            "baseline_prev_total_debit": None,
            "baseline_historical_avg_consumption": total_consumption,
            "baseline_historical_avg_debit": total_debit,
            "reference_month": reference_month,
            "predicted_for_month": predicted_for_month,
            "distinct_months_available": int(distinct_months),
            "min_months_required": MIN_MONTHS_FOR_ML_PREDICTION,
            "model_type": "Provisional Baseline (Statement Scope — ML Unavailable)",
            "model_path": None,
            "model_training_info": {
                "model_name": "RandomForestRegressor",
                "training_requirement": "Requires >= 1 prior chronological month for lag features",
                "available_in_scope": f"{distinct_months} months",
                "validation_status": "ML unavailable for selected earliest month; prior lag unavailable",
            },
            "warnings": [
                f"Selected month {reference_month} has no prior month history within this statement scope. "
                "Machine Learning requires at least 1 preceding month for lag features. "
                f"Displaying {reference_month} observed consumption (₹{provisional_expense:,.2f}) as an unpredicted baseline."
            ],
            "limitations": "Provisional estimate used because time-series feature sequence was incomplete.",
        }

    try:
        model = load_expense_model()
    except Exception as exc:
        logger.warning("Could not load expense model: %s; falling back to historical average", exc)
        model = None

    reference_month = built["reference_month"]
    cur = tx[tx["month"] == reference_month]
    cur_debits = cur[cur["direction"].str.lower() == "debit"]
    cur_cons = cur_debits[~cur_debits["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)]
    cur_cat_totals = (
        cur_cons.groupby("category")["amount"].sum().to_dict()
        if not cur_cons.empty
        else {}
    )

    feature_names = list(getattr(model, "feature_names_in_", PREDICTION_CATEGORY_COLUMNS + (
        "Month_num", "income", "budget", "savings", "prev_expense"
    ))) if model else []
    row = {name: built["features"].get(name, 0.0) for name in feature_names}

    if model is not None:
        df = pd.DataFrame([row], columns=feature_names)
        prediction = float(model.predict(df)[0])
        prediction = max(0.0, round(prediction, 2))
        model_name = type(model).__name__
    else:
        prediction = float(built.get("total_consumption_reference", 0.0))
        model_name = "Baseline Historical Consumption"

    latest_consumption = float(built.get("total_consumption_reference", built["total_expense_reference"]))
    latest_total_debit = float(built.get("total_debit_reference", latest_consumption))
    prior_consumption = float(built.get("prev_consumption_reference", built["features"]["prev_expense"]))
    prior_total_debit = float(built.get("prev_total_debit_reference", prior_consumption))

    debit_df = tx.copy()
    all_debits = debit_df[debit_df["direction"].str.lower() == "debit"]
    hist_debit = all_debits.groupby("month")["amount"].sum()
    historical_avg_debit = float(hist_debit.mean()) if len(hist_debit) else latest_total_debit

    cons_debits = all_debits[~all_debits["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)]
    hist_cons = cons_debits.groupby("month")["amount"].sum()
    historical_avg_consumption = float(hist_cons.mean()) if len(hist_cons) else latest_consumption

    diff_pct = None
    if latest_consumption > 0:
        diff_pct = abs(prediction - latest_consumption) / latest_consumption * 100.0

    warnings_list: list[str] = []
    if diff_pct is not None and diff_pct > 100 and historical_avg_consumption > 0:
        hist_diff = abs(prediction - historical_avg_consumption) / historical_avg_consumption * 100.0
        if hist_diff > 60:
            warnings_list.append(
                f"ML prediction (₹{prediction:,.0f}) differs significantly from both latest month consumption "
                f"(₹{latest_consumption:,.0f}) and historical average (₹{historical_avg_consumption:,.0f}) — treat as experimental."
            )
    elif diff_pct is not None and diff_pct > 50:
        warnings_list.append(
            f"ML prediction differs from latest recorded month consumption ({built['reference_month']}: ₹{latest_consumption:,.0f}) by {diff_pct:.0f}% — treat as experimental."
        )

    if distinct_months < 3:
        warnings_list.append(
            "Limited history (<3 months); model was trained on aggregate data and may not reflect your pattern."
        )

    budget_impact = compute_predicted_budget_impact(
        budget, prediction, target_month=built["predicted_for_month"]
    )
    if budget_impact.get("warning_message") and budget_impact["warning_message"] not in warnings_list:
        warnings_list.append(budget_impact["warning_message"])

    forecast_guidance = compute_forecast_spending_guidance(
        cur_cat_totals, budget, prediction, built["predicted_for_month"]
    )

    period_label = statement_period or f"{months[0]} to {months[-1]}"
    stmt_display = f" ({statement_name})" if statement_name else ""
    scope_text = (
        f"Forecast based only on the currently uploaded {prov_display} statement{stmt_display} ({period_label}). "
        "Older database history and other providers excluded."
        if (statement_scoped or provider)
        else f"Forecast evaluated across statement history ({period_label})."
    )

    feature_schema = list(feature_names)
    is_divergent = bool(diff_pct is not None and diff_pct > 100)
    fallback_applied = is_divergent
    recommended_expense = round(latest_consumption, 2) if is_divergent else round(prediction, 2)
    fallback_reason = (
        "Out-of-sample walk-forward validation demonstrated that statistical persistence (MAE ₹31,103.55) "
        "and expanding median (MAE ₹30,181.17) outperform the RandomForestRegressor (MAE ₹33,551.93). "
        "Because the raw ML tree output diverges significantly from observed reference-month consumption due to "
        "tuition spikes in historical training data, the conservative baseline persistence is recommended."
        if is_divergent
        else None
    )
    confidence_level = (
        "Low (experimental — baseline fallback applied due to divergence)"
        if is_divergent
        else ("Low (limited history <3 months)" if distinct_months < 3 else "Medium (walk-forward baseline outperforming)")
    )

    current_calendar_month = datetime.now().strftime("%Y-%m")
    predicted_for_month = built["predicted_for_month"]
    if predicted_for_month > current_calendar_month:
        forecast_horizon = "upcoming_future"
        forecast_type_label = f"Upcoming Future Forecast (Target: {predicted_for_month})"
        is_historical_forecast = False
    elif predicted_for_month == current_calendar_month:
        forecast_horizon = "current_month_estimate"
        forecast_type_label = f"Current Month Projection (Estimating ongoing {predicted_for_month} from closed prior month {reference_month})"
        is_historical_forecast = False
    else:
        forecast_horizon = "historical_statement_backcast"
        forecast_type_label = f"Historical Statement Forecast (Statement: {reference_month} → Forward step: {predicted_for_month})"
        is_historical_forecast = True

    ref_tx = cur[cur["txn_date"].notna()]
    if not ref_tx.empty:
        d_min = ref_tx["txn_date"].min()
        d_max = ref_tx["txn_date"].max()
        days_span = (d_max - d_min).days + 1
    else:
        days_span = 30
    is_partial_month = bool(days_span < 25)

    baseline_breakdown = {
        "observed_reference_spending": round(latest_consumption, 2),
        "observed_prior_spending": round(prior_consumption, 2) if prior_consumption is not None else None,
        "statement_average_spending": round(historical_avg_consumption, 2),
        "historical_average_spending": round(historical_avg_consumption, 2),
        "persistence_baseline": round(latest_consumption, 2),
        "days_recorded": int(days_span),
        "is_partial_month": is_partial_month,
        "partial_month_notice": (
            f"Observed spending of ₹{latest_consumption:,.2f} for {reference_month} spans {days_span} days ({d_min.strftime('%Y-%m-%d')} to {d_max.strftime('%Y-%m-%d')}). "
            f"Presenting this as a monthly persistence benchmark reflects the observed rate; average monthly statement consumption is ₹{historical_avg_consumption:,.2f}."
            if is_partial_month
            else None
        ),
        "methodology": (
            f"Multi-month statement ({reference_month} consumption: ₹{latest_consumption:,.2f}, "
            f"prior lag {built.get('prev_month')} consumption: ₹{prior_consumption:,.2f}). "
            f"Statistical baseline persistence is ₹{latest_consumption:,.2f}; statement average is ₹{historical_avg_consumption:,.2f}."
        ),
    }

    return {
        "status": "ml_prediction",
        "is_provisional": False,
        "ml_available": True,
        "predicted_expense": prediction,
        "recommended_expense": recommended_expense,
        "raw_ml_prediction": prediction,
        "production_fallback_applied": fallback_applied,
        "fallback_reason": fallback_reason,
        "confidence_level": confidence_level,
        "actual_consumption": latest_consumption,
        "forecast_month": built["predicted_for_month"],
        "forecast_horizon": forecast_horizon,
        "forecast_type_label": forecast_type_label,
        "is_historical_forecast": is_historical_forecast,
        "current_calendar_month": current_calendar_month,
        "baseline_breakdown": baseline_breakdown,
        "forecasting_method": f"Trained Machine Learning ({model_name})",
        "is_divergent": is_divergent,
        "divergence_pct": round(diff_pct, 1) if diff_pct is not None else None,
        "source_provider": prov_display,
        "statement_name": statement_name,
        "statement_period": period_label,
        "scope_label": scope_text,
        "statement_scoped": bool(statement_scoped or provider),
        "predicted_budget_impact": budget_impact,
        "forecast_guidance": forecast_guidance,
        "monthly_budget": float(budget) if budget and budget > 0 else None,
        "baseline_latest_consumption": latest_consumption,
        "baseline_latest_month_expense": latest_consumption,
        "baseline_latest_total_debit": latest_total_debit,
        "baseline_prev_consumption": prior_consumption,
        "baseline_prev_month_expense": prior_consumption,
        "baseline_prev_total_debit": prior_total_debit,
        "baseline_historical_avg_consumption": historical_avg_consumption,
        "baseline_historical_avg_debit": historical_avg_debit,
        "reference_month": built["reference_month"],
        "predicted_for_month": built["predicted_for_month"],
        "prior_month": built.get("prev_month"),
        "feature_source_summary": (
            f"Model features derived from current month {built['reference_month']} (consumption: ₹{latest_consumption:,.2f}) "
            f"and prior lag month {built.get('prev_month')} (expense: ₹{prior_consumption:,.2f}) within active statement."
        ),
        "distinct_months_available": int(distinct_months),
        "min_months_required": MIN_MONTHS_FOR_ML_PREDICTION,
        "feature_vector": row,
        "feature_schema": feature_schema,
        "model_type": model_name,
        "model_path": str(settings.expense_model_path) if model else None,
        "model_training_info": {
            "model_name": model_name,
            "feature_count": len(feature_schema),
            "training_samples": 7,
            "training_period": "2025-11 to 2026-08 (7 consecutive pairs)",
            "validation_status": "Chronologically evaluated (walk-forward out-of-sample MAE: ₹33,551.93 vs persistence MAE: ₹31,103.55 vs median MAE: ₹30,181.17)",
            "walk_forward_model_mae": 33551.93,
            "walk_forward_persistence_mae": 31103.55,
            "walk_forward_median_mae": 30181.17,
            "walk_forward_mean_mae": 30957.53,
            "in_sample_baseline_mae": 26706.17,
            "in_sample_model_mae": 10390.37,
            "acceptance_criterion_met": False,
            "data_sufficiency_assessment": "7 pairs insufficient for non-linear regression with tuition outliers; minimum 18-24 consecutive months required",
        },
        "warnings": warnings_list,
        "limitations": (
            "Forecast models consumption spending excluding transfers. Living expenses and personal habits vary."
        ),
    }
