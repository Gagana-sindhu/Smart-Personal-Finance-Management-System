"""
Financial formulas (single source of truth for dashboard/API).

Definitions:
- total_debit: sum of debit amounts in scope (optionally excluding non-consumption categories).
- total_credit: sum of credit amounts in scope (refunds/incoming transfers — not treated as salary).
- net_cash_flow: total_credit - total_debit (positive => more money in than out in period).
- consumption_debit: debits excluding Personal Transfer and similar non-consumption categories.
- monthly_budget_risk: consumption_debit for selected month vs user-entered monthly_budget.
- estimated_savings: user_entered_monthly_income - consumption_debit for selected month
  (null when income not set by user).
- statement_credits_total: credits in period (informational; not auto-labeled as income).
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from typing import Any

import pandas as pd

from config.categories import (
    DISCRETIONARY_CATEGORIES,
    ESSENTIAL_CATEGORIES,
    NON_CONSUMPTION_DEBIT_CATEGORIES,
)

FORMULA_DOC = __doc__


def _prepare_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    out["txn_date"] = pd.to_datetime(out["txn_date"], errors="coerce")
    out = out.dropna(subset=["txn_date"])
    out["month"] = out["txn_date"].dt.to_period("M").astype(str)
    return out


def detect_available_months(df: pd.DataFrame) -> list[str]:
    prepared = _prepare_df(df)
    if prepared.empty:
        return []
    return sorted(prepared["month"].unique().tolist())


def month_date_bounds(month: str) -> tuple[date, date]:
    dt = datetime.strptime(month + "-01", "%Y-%m-%d").date()
    last = calendar.monthrange(dt.year, dt.month)[1]
    return dt, date(dt.year, dt.month, last)


def month_coverage(df: pd.DataFrame, month: str) -> dict[str, Any]:
    """Whether the month has txn activity and if calendar month appears complete."""
    prepared = _prepare_df(df)
    if prepared.empty:
        return {"month": month, "has_data": False, "is_complete": False, "txn_count": 0}
    start, end = month_date_bounds(month)
    in_month = prepared[prepared["month"] == month]
    if in_month.empty:
        return {"month": month, "has_data": False, "is_complete": False, "txn_count": 0}
    max_day = in_month["txn_date"].max().date()
    min_day = in_month["txn_date"].min().date()
    # Heuristic: incomplete if data ends before last 3 days of month (statement still open).
    is_complete = max_day >= date(end.year, end.month, max(1, end.day - 2))
    return {
        "month": month,
        "has_data": True,
        "is_complete": bool(is_complete),
        "txn_count": int(len(in_month)),
        "first_txn_date": min_day.isoformat(),
        "last_txn_date": max_day.isoformat(),
    }


def filter_by_month(df: pd.DataFrame, month: str | None) -> pd.DataFrame:
    prepared = _prepare_df(df)
    if prepared.empty or not month:
        return prepared
    return prepared[prepared["month"] == month]


def filter_by_months(df: pd.DataFrame, months: list[str] | None) -> pd.DataFrame:
    prepared = _prepare_df(df)
    if prepared.empty or not months:
        return prepared
    return prepared[prepared["month"].isin(months)]


def consumption_debit_mask(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=bool)
    is_debit = df["direction"].str.lower() == "debit"
    non_consumption = df["category"].isin(NON_CONSUMPTION_DEBIT_CATEGORIES)
    return is_debit & ~non_consumption


def compute_budget_tracker(
    monthly_budget: float | None,
    consumption: float,
    month_label: str = "",
    is_single_month_selected: bool = True,
) -> dict[str, Any]:
    """Calculate budget utilization, remaining budget, over-budget amount, and status alerts.

    Status thresholds per specification:
    - Below 80%: Within budget
    - From 80% to below 100%: Approaching budget limit
    - At or above 100%: Budget exceeded
    """
    consumption = float(max(0.0, consumption or 0.0))
    budget_val = (
        float(monthly_budget)
        if monthly_budget is not None and monthly_budget > 0
        else None
    )

    if budget_val is None:
        return {
            "target_month": month_label,
            "monthly_budget": None,
            "consumption_spending": round(consumption, 2),
            "remaining_budget": None,
            "utilization_pct": None,
            "overrun_amount": 0.0,
            "progress_pct": 0.0,
            "status": "no_budget",
            "status_title": "No budget set",
            "status_message": "Set a monthly budget above to track spending and receive alerts.",
            "alert_level": "info",
            "is_single_month_selected": is_single_month_selected,
            "evaluation_context": (
                f"Selected month ({month_label})"
                if is_single_month_selected
                else f"Latest active month ({month_label})"
            ),
        }

    remaining = round(budget_val - consumption, 2)
    utilization_pct = round((consumption / budget_val) * 100.0, 1)
    overrun = round(max(0.0, consumption - budget_val), 2)
    progress_pct = round(min(1.0, max(0.0, consumption / budget_val)), 3)

    if utilization_pct < 80.0:
        status = "within_budget"
        status_title = "Within budget"
        status_message = f"You have ₹{remaining:,.0f} remaining in your monthly budget."
        alert_level = "success"
    elif utilization_pct < 100.0:
        status = "approaching_limit"
        status_title = "Approaching budget limit"
        status_message = (
            f"You have used {utilization_pct:.1f}% of your budget. "
            f"Monitor your upcoming expenses. (Remaining: ₹{remaining:,.0f})"
        )
        alert_level = "warning"
    else:
        status = "budget_exceeded"
        status_title = "Budget exceeded"
        if overrun > 0:
            status_message = f"Your spending has exceeded your budget by ₹{overrun:,.0f}."
        else:
            status_message = f"Your spending has reached exactly 100% of your monthly budget (₹{budget_val:,.0f})."
        alert_level = "error"

    return {
        "target_month": month_label,
        "monthly_budget": budget_val,
        "consumption_spending": round(consumption, 2),
        "remaining_budget": remaining,
        "utilization_pct": utilization_pct,
        "overrun_amount": overrun,
        "progress_pct": progress_pct,
        "status": status,
        "status_title": status_title,
        "status_message": status_message,
        "alert_level": alert_level,
        "is_single_month_selected": is_single_month_selected,
        "evaluation_context": (
            f"Selected month ({month_label})"
            if is_single_month_selected
            else f"Latest active month ({month_label})"
        ),
    }


calculate_budget_tracker = compute_budget_tracker


def compute_predicted_budget_impact(
    monthly_budget: float | None,
    predicted_expense: float | None,
    target_month: str = "",
) -> dict[str, Any]:
    """Evaluate predicted next-month consumption against user monthly budget."""
    pred_val = (
        float(predicted_expense)
        if predicted_expense is not None and predicted_expense > 0
        else None
    )
    budget_val = (
        float(monthly_budget)
        if monthly_budget is not None and monthly_budget > 0
        else None
    )

    if pred_val is None:
        return {
            "predicted_consumption": 0.0,
            "monthly_budget": budget_val,
            "predicted_difference": None,
            "predicted_remaining": None,
            "predicted_overrun": 0.0,
            "predicted_utilization_pct": None,
            "is_over_budget": False,
            "risk_level": "Provisional",
            "risk_code": "provisional",
            "risk_badge": "⚪ Provisional",
            "risk_reason": "Expense forecast unavailable; requires at least two distinct calendar months of history.",
            "expected_budget_gap": 0.0,
            "risk_methodology": "Rule-based financial risk assessment comparing machine learning forecast against user-configured monthly budget threshold.",
            "warning_message": None,
            "status_message": "Prediction unavailable; requires at least two distinct calendar months of history.",
            "alert_level": "info",
        }

    if budget_val is None:
        return {
            "predicted_consumption": round(pred_val, 2),
            "monthly_budget": None,
            "predicted_difference": None,
            "predicted_remaining": None,
            "predicted_overrun": 0.0,
            "predicted_utilization_pct": None,
            "is_over_budget": False,
            "risk_level": "Unconfigured",
            "risk_code": "unconfigured",
            "risk_badge": "⚪ Budget Not Set",
            "risk_reason": f"Predicted consumption for {target_month or 'next month'} is ₹{pred_val:,.0f}. Set a monthly budget to assess risk.",
            "expected_budget_gap": 0.0,
            "risk_methodology": "Rule-based financial risk assessment comparing machine learning forecast against user-configured monthly budget threshold.",
            "warning_message": None,
            "status_message": (
                f"Predicted consumption for {target_month or 'next month'} is ₹{pred_val:,.0f}. "
                "Set a monthly budget to evaluate impact."
            ),
            "alert_level": "info",
        }

    diff = round(budget_val - pred_val, 2)
    utilization_pct = round((pred_val / budget_val) * 100.0, 1)
    is_over = pred_val > budget_val
    overrun = round(max(0.0, pred_val - budget_val), 2)
    remaining = round(max(0.0, diff), 2)

    if is_over:
        warning_msg = (
            f"Your predicted expenses are ₹{overrun:,.0f} above your monthly budget. "
            "Consider reducing planned expenses."
        )
        status_msg = f"Predicted budget overrun of ₹{overrun:,.0f} ({utilization_pct:.1f}% budget utilization)."
        alert_level = "warning"
    else:
        warning_msg = None
        status_msg = (
            f"Predicted consumption is within budget with ₹{remaining:,.0f} remaining "
            f"({utilization_pct:.1f}% budget utilization)."
        )
        alert_level = "success"

    # Rule-based budget risk classification
    if utilization_pct <= 85.0:
        risk_level = "Low Risk"
        risk_code = "low"
        risk_badge = "🟢 Low Risk"
        risk_reason = (
            f"Forecast of ₹{pred_val:,.0f} utilizes {utilization_pct:.1f}% of your ₹{budget_val:,.0f} monthly budget "
            f"(comfortably within limits with ₹{remaining:,.0f} safety buffer)."
        )
    elif utilization_pct <= 105.0:
        risk_level = "Medium Risk"
        risk_code = "medium"
        risk_badge = "🟡 Medium Risk"
        if is_over:
            risk_reason = (
                f"Forecast of ₹{pred_val:,.0f} slightly exceeds your ₹{budget_val:,.0f} monthly budget by ₹{overrun:,.0f} "
                f"({utilization_pct:.1f}% utilization). Modest spending discipline is advised."
            )
        else:
            risk_reason = (
                f"Forecast of ₹{pred_val:,.0f} approaches {utilization_pct:.1f}% of your ₹{budget_val:,.0f} monthly budget "
                f"with ₹{remaining:,.0f} buffer remaining. Monitor discretionary outlays."
            )
    else:
        risk_level = "High Risk"
        risk_code = "high"
        risk_badge = "🔴 High Risk"
        risk_reason = (
            f"Forecast of ₹{pred_val:,.0f} materially exceeds your ₹{budget_val:,.0f} monthly budget by ₹{overrun:,.0f} "
            f"({utilization_pct:.1f}% utilization). Discretionary spending reductions are strongly recommended."
        )

    return {
        "predicted_consumption": round(pred_val, 2),
        "monthly_budget": budget_val,
        "predicted_difference": diff,
        "predicted_remaining": remaining,
        "predicted_overrun": overrun,
        "predicted_utilization_pct": utilization_pct,
        "is_over_budget": is_over,
        "risk_level": risk_level,
        "risk_code": risk_code,
        "risk_badge": risk_badge,
        "risk_reason": risk_reason,
        "expected_budget_gap": overrun,
        "risk_methodology": "Rule-based financial risk assessment comparing machine learning forecast against user-configured monthly budget threshold.",
        "warning_message": warning_msg,
        "status_message": status_msg,
        "alert_level": alert_level,
    }


def compute_category_insights(
    current_cat_totals: dict[str, float],
    prev_cat_totals: dict[str, float] | None = None,
    total_consumption: float = 0.0,
    comparison_month: str | None = None,
) -> dict[str, Any]:
    """Calculate category shares, MoM changes, highest spending category, and reviewable items."""
    total_consumption = float(total_consumption or sum(current_cat_totals.values()))
    sorted_items = sorted(
        current_cat_totals.items(), key=lambda kv: kv[1], reverse=True
    )

    highest_cat = sorted_items[0][0] if sorted_items else None
    highest_amt = float(sorted_items[0][1]) if sorted_items else 0.0
    highest_pct = (
        round((highest_amt / total_consumption * 100.0), 1)
        if total_consumption > 0
        else 0.0
    )

    categories_detail = []
    increased_cats = []
    discretionary_cats = []
    reviewable_cats = []

    for name, amt in sorted_items:
        amt = float(amt)
        pct = (
            round((amt / total_consumption * 100.0), 1)
            if total_consumption > 0
            else 0.0
        )
        prev_amt = (
            float(prev_cat_totals.get(name, 0.0))
            if prev_cat_totals is not None
            else None
        )

        mom_change = None
        mom_pct_change = None
        is_increased = False

        if prev_amt is not None:
            mom_change = round(amt - prev_amt, 2)
            if prev_amt > 0:
                mom_pct_change = round((mom_change / prev_amt) * 100.0, 1)
            elif amt > 0:
                mom_pct_change = 100.0
            if mom_change > 0:
                is_increased = True
                increased_cats.append(name)

        is_disc = (
            name in DISCRETIONARY_CATEGORIES or name not in ESSENTIAL_CATEGORIES
        )
        if is_disc:
            discretionary_cats.append(name)
            if amt > 0 or is_increased:
                reviewable_cats.append(name)

        categories_detail.append(
            {
                "category": name,
                "amount": round(amt, 2),
                "pct_of_consumption": pct,
                "prev_amount": round(prev_amt, 2) if prev_amt is not None else None,
                "mom_change": mom_change,
                "mom_pct_change": mom_pct_change,
                "is_increased": is_increased,
                "is_discretionary": is_disc,
            }
        )

    disc_items = [item for item in categories_detail if item["is_discretionary"]]
    highest_disc = disc_items[0]["category"] if disc_items else None
    highest_disc_amt = disc_items[0]["amount"] if disc_items else 0.0

    return {
        "highest_category": highest_cat,
        "highest_amount": round(highest_amt, 2),
        "highest_pct": highest_pct,
        "highest_discretionary_category": highest_disc,
        "highest_discretionary_amount": round(highest_disc_amt, 2),
        "categories": categories_detail,
        "increased_categories": increased_cats,
        "discretionary_categories": discretionary_cats,
        "reviewable_categories": reviewable_cats,
        "comparison_month": comparison_month,
        "has_comparison": prev_cat_totals is not None,
    }


def compute_spending_guidance(
    current_cat_totals: dict[str, float],
    prev_cat_totals: dict[str, float] | None = None,
    monthly_budget: float | None = None,
    consumption: float = 0.0,
    predicted_expense: float | None = None,
    month_label: str = "",
    is_single_month_selected: bool = True,
) -> dict[str, Any]:
    """Generate practical, actionable spending reduction suggestions and illustrative targets."""
    consumption = float(consumption or sum(current_cat_totals.values()))
    budget_val = (
        float(monthly_budget)
        if monthly_budget is not None and monthly_budget > 0
        else None
    )
    over_budget_amt = max(0.0, consumption - budget_val) if budget_val else 0.0
    pred_overrun = (
        max(0.0, float(predicted_expense) - budget_val)
        if (predicted_expense and budget_val and predicted_expense > budget_val)
        else 0.0
    )

    amount_to_reduce = max(over_budget_amt, pred_overrun)
    is_over = amount_to_reduce > 0

    insights = compute_category_insights(
        current_cat_totals, prev_cat_totals, consumption
    )
    categories = insights["categories"]

    suggestions: list[str] = []
    reduction_targets: list[dict[str, Any]] = []

    if not current_cat_totals or consumption == 0.0:
        if not budget_val:
            empty_status = "Budget not set — configure a monthly budget to evaluate spending"
        elif consumption == budget_val:
            empty_status = "No reduction required — exactly at budget"
        else:
            empty_status = "No reduction required — within budget"
        return {
            "suggestions": ["No consumption spending recorded in this period."],
            "reduction_targets": [],
            "amount_to_reduce": 0.0,
            "required_reduction": 0.0,
            "combined_potential_savings": 0.0,
            "remaining_gap": 0.0,
            "savings_coverage_pct": None,
            "savings_coverage_label": "Not applicable",
            "reduction_status": empty_status,
            "is_over_budget": False,
            "disclaimer": "Analytical suggestions only; essential expenses are preserved.",
            "data_status": "insufficient",
            "data_message": "No expense data recorded in the selected period.",
        }

    # 1. Budget alert or status suggestion
    context_prefix = "" if (is_single_month_selected or not month_label) else f"In latest active month ({month_label}): "
    if over_budget_amt > 0:
        suggestions.append(
            f"{context_prefix}Your current spending has exceeded your monthly budget by ₹{over_budget_amt:,.0f}. "
            "Focus on pausing discretionary purchases for the remainder of this month."
        )
    elif budget_val and consumption > 0:
        remaining_budget = budget_val - consumption
        suggestions.append(
            f"{context_prefix}Spending of ₹{consumption:,.0f} is within your monthly budget of ₹{budget_val:,.0f} "
            f"(₹{remaining_budget:,.0f} remaining). No reduction required — within budget."
        )

    if pred_overrun > 0:
        suggestions.append(
            f"Your predicted consumption is ₹{pred_overrun:,.0f} above your monthly budget. "
            "Consider postponing discretionary purchases and setting a weekly spending limit."
        )

    # 2. Check top discretionary categories (Shopping, Food, Entertainment, Others)
    disc_items = [c for c in categories if c["is_discretionary"] and c["amount"] > 0]
    for item in disc_items[:3]:
        cat_name = item["category"]
        amt = item["amount"]
        pct = item["pct_of_consumption"]
        mom = item["mom_change"]

        if cat_name.lower() in {"shopping"}:
            msg = f"Shopping is one of your highest discretionary categories (₹{amt:,.0f}, {pct}% of spending). Review upcoming non-essential purchases."
            if mom is not None and mom > 0:
                msg += f" (Increased by ₹{mom:,.0f} from previous month)."
            suggestions.append(msg)
        elif cat_name.lower() in {"food", "food & dining"}:
            msg = f"Food & Dining spending is ₹{amt:,.0f} ({pct}% of spending). Consider limiting dining out or food delivery orders."
            if mom is not None and mom > 0:
                msg += f" (Increased by ₹{mom:,.0f} from previous month)."
            suggestions.append(msg)
        elif cat_name.lower() in {"entertainment"}:
            msg = f"Entertainment accounts for ₹{amt:,.0f} ({pct}% of spending). Review active digital subscriptions and leisure expenses."
            suggestions.append(msg)
        elif cat_name.lower() in {"others", "uncategorized"}:
            if amt > 100:
                suggestions.append(
                    f"You have ₹{amt:,.0f} in unclassified spending ({cat_name}). "
                    "Review and reclassify these transactions to gain clearer budget visibility."
                )

    # 3. Mention increased categories if any
    for item in categories:
        if (
            item["is_discretionary"]
            and item["is_increased"]
            and item["category"] not in [d["category"] for d in disc_items[:3]]
        ):
            mom = item["mom_change"]
            suggestions.append(
                f"{item['category']} spending increased by ₹{mom:,.0f} compared to the previous month. Monitor this trend."
            )

    # 4. Illustrative reduction targets if over budget
    total_disc_spend = sum(item["amount"] for item in disc_items)
    if is_over and total_disc_spend > 0:
        for item in disc_items:
            cat_name = item["category"]
            spend = item["amount"]
            cut_rate = 0.20
            target_cut = round(spend * cut_rate, 0)
            if target_cut >= 50:
                reduction_targets.append(
                    {
                        "category": cat_name,
                        "current_spend": spend,
                        "target_reduction": target_cut,
                        "reduction_pct": int(cut_rate * 100),
                        "projected_spend": round(spend - target_cut, 0),
                        "rationale": f"Reducing {cat_name} by {int(cut_rate * 100)}% saves ₹{target_cut:,.0f} toward your budget target.",
                    }
                )

    # 5. Combined potential savings & remaining budget gap
    combined_potential_savings = sum(rt["target_reduction"] for rt in reduction_targets)

    if is_over and amount_to_reduce > 0:
        remaining_gap = max(0.0, round(amount_to_reduce - combined_potential_savings, 2))
        if combined_potential_savings > 0:
            raw_pct = (combined_potential_savings / amount_to_reduce) * 100.0
            coverage_pct = round(min(raw_pct, 100.0), 1)
            savings_coverage_label = (
                f"{coverage_pct:.1f}% (Fully covered)"
                if raw_pct >= 100.0
                else f"{coverage_pct:.1f}%"
            )
            reduction_status = "Fully covered" if remaining_gap == 0 else "Partially covered"
            if remaining_gap > 0:
                suggestions.append(
                    f"Proposed discretionary reductions provide ₹{combined_potential_savings:,.0f} in potential savings, "
                    f"covering {coverage_pct}% of the required reduction. An additional budget gap of ₹{remaining_gap:,.0f} "
                    "remains to be addressed."
                )
            else:
                suggestions.append(
                    f"Proposed discretionary reductions provide ₹{combined_potential_savings:,.0f} in potential savings, "
                    f"which fully covers the required ₹{amount_to_reduce:,.0f} reduction."
                )
        else:
            coverage_pct = 0.0
            savings_coverage_label = "0.0%"
            reduction_status = "Uncovered — no discretionary savings available"
            suggestions.append(
                "No discretionary category savings opportunities were identified (all tracked spending was in essential categories). "
                "Review broader fixed commitments or non-statement lifestyle expenses to address the budget deficit."
            )
    else:
        # Within budget or budget not set: savings coverage is mathematically undefined and no reduction is required
        remaining_gap = 0.0
        coverage_pct = None
        savings_coverage_label = "Not applicable"
        if not budget_val:
            reduction_status = "Budget not set — configure a monthly budget to evaluate spending"
        elif consumption == budget_val:
            reduction_status = "No reduction required — exactly at budget"
        else:
            reduction_status = "No reduction required — within budget"

        if total_disc_spend > 0 and budget_val:
            if consumption == budget_val:
                suggestions.append(
                    f"Tracked spending of ₹{consumption:,.0f} is exactly at your budget limit of ₹{budget_val:,.0f}. "
                    "No spending cuts are necessary."
                )
            else:
                suggestions.append(
                    f"Tracked discretionary spending is ₹{total_disc_spend:,.0f}, which remains well within your budget limit. "
                    "No spending cuts are necessary."
                )

    # 6. Essential preservation notice
    essential_items = [
        c for c in categories if not c["is_discretionary"] and c["amount"] > 0
    ]
    if essential_items:
        ess_names = ", ".join(
            f"{c['category']} (₹{c['amount']:,.0f})" for c in essential_items[:3]
        )
        suggestions.append(
            f"Essential spending such as {ess_names} is preserved and excluded from reduction targets."
        )

    if not suggestions:
        suggestions.append(
            "Your spending is within typical patterns. Continue monitoring category totals."
        )

    return {
        "suggestions": suggestions,
        "reduction_targets": reduction_targets,
        "amount_to_reduce": round(amount_to_reduce, 2),
        "required_reduction": round(amount_to_reduce, 2),
        "combined_potential_savings": round(combined_potential_savings, 2),
        "remaining_gap": round(remaining_gap, 2),
        "savings_coverage_pct": coverage_pct,
        "savings_coverage_label": savings_coverage_label,
        "reduction_status": reduction_status,
        "is_over_budget": is_over,
        "disclaimer": (
            "Illustrative spending reduction guidance based on discretionary expense history. "
            "Essential expenses (Education, Healthcare, Utilities) are preserved and excluded from reduction suggestions. "
            "These are analytical recommendations, not guaranteed savings or mandatory limits."
        ),
        "data_status": "sufficient" if len(current_cat_totals) > 0 else "insufficient",
        "data_message": (
            None
            if len(current_cat_totals) > 0
            else "Insufficient data to provide guidance."
        ),
    }


def compute_forecast_spending_guidance(
    current_cat_totals: dict[str, float],
    monthly_budget: float | None,
    predicted_expense: float,
    predicted_for_month: str = "",
) -> dict[str, Any]:
    """
    Generate actionable spending reduction recommendations specifically targeting
    the upcoming forecast budget gap.
    """
    budget_val = (
        float(monthly_budget)
        if monthly_budget is not None and monthly_budget > 0
        else None
    )
    predicted_val = float(predicted_expense) if predicted_expense is not None else 0.0
    forecast_gap = max(0.0, round(predicted_val - budget_val, 2)) if budget_val else 0.0
    is_over = forecast_gap > 0

    sorted_cats = sorted(current_cat_totals.items(), key=lambda kv: kv[1], reverse=True)
    disc_items = [
        {"category": c, "amount": float(a)}
        for c, a in sorted_cats
        if (c in DISCRETIONARY_CATEGORIES or c not in ESSENTIAL_CATEGORIES) and a > 0
    ]

    suggestions: list[str] = []
    reduction_targets: list[dict[str, Any]] = []

    m_str = f" for {predicted_for_month}" if predicted_for_month else ""

    if not current_cat_totals or predicted_val == 0.0:
        if not budget_val:
            fore_empty_status = "Budget not set — configure a monthly budget to evaluate spending"
        elif predicted_val == budget_val:
            fore_empty_status = "No reduction required — exactly at budget"
        else:
            fore_empty_status = "No reduction required — within budget"
        return {
            "target_gap": 0.0,
            "required_reduction": 0.0,
            "combined_potential_savings": 0.0,
            "remaining_gap": 0.0,
            "savings_coverage_pct": None,
            "savings_coverage_label": "Not applicable",
            "reduction_status": fore_empty_status,
            "reduction_targets": [],
            "suggestions": ["No category consumption data available to formulate forecast guidance."],
            "is_over_budget": False,
            "predicted_for_month": predicted_for_month,
            "disclaimer": "Analytical recommendations only; essential living expenses are preserved.",
        }

    if is_over:
        suggestions.append(
            f"Forecast consumption{m_str} is ₹{predicted_val:,.0f}, creating an expected budget gap of ₹{forecast_gap:,.0f} "
            f"against your ₹{budget_val:,.0f} monthly limit. Proactive discretionary reductions below are recommended."
        )

        total_disc_spend = sum(item["amount"] for item in disc_items)
        if total_disc_spend > 0:
            for item in disc_items:
                cat_name = item["category"]
                spend = item["amount"]
                cut_rate = 0.20
                target_cut = round(spend * cut_rate, 0)
                if target_cut >= 50:
                    reduction_targets.append(
                        {
                            "category": cat_name,
                            "current_spend": spend,
                            "reduction_pct": int(cut_rate * 100),
                            "target_reduction": target_cut,
                            "projected_spend": round(spend - target_cut, 0),
                            "rationale": f"Trimming {cat_name} by {int(cut_rate * 100)}% recovers ₹{target_cut:,.0f} toward closing the next-month gap.",
                        }
                    )
        combined_potential_savings = sum(rt["target_reduction"] for rt in reduction_targets)
        remaining_gap = max(0.0, round(forecast_gap - combined_potential_savings, 2))
        if combined_potential_savings > 0:
            raw_pct = (combined_potential_savings / forecast_gap) * 100.0
            coverage_pct = round(min(raw_pct, 100.0), 1)
            savings_coverage_label = (
                f"{coverage_pct:.1f}% (Fully covered)"
                if raw_pct >= 100.0
                else f"{coverage_pct:.1f}%"
            )
            reduction_status = "Fully covered" if remaining_gap == 0 else "Partially covered"
            if remaining_gap > 0:
                suggestions.append(
                    f"Proposed discretionary optimizations provide ₹{combined_potential_savings:,.0f} in potential savings "
                    f"({coverage_pct}% of the ₹{forecast_gap:,.0f} forecast gap). An uncovered gap of ₹{remaining_gap:,.0f} "
                    "remains; consider limiting general non-essential outings or postponing large purchases."
                )
            else:
                suggestions.append(
                    f"Proposed discretionary optimizations provide ₹{combined_potential_savings:,.0f} in potential savings, "
                    f"which completely closes the ₹{forecast_gap:,.0f} forecast gap."
                )
        else:
            coverage_pct = 0.0
            savings_coverage_label = "0.0%"
            reduction_status = "Uncovered — no discretionary savings available"
            suggestions.append(
                "No discretionary category savings opportunities were identified for next month (baseline spending is concentrated in essential categories). "
                "Consider reviewing fixed recurring expenses or adjusting budget allocations."
            )
    elif budget_val:
        buffer = round(budget_val - predicted_val, 2)
        if buffer == 0.0:
            reduction_status = "No reduction required — exactly at budget"
            suggestions.append(
                f"Forecast consumption{m_str} of ₹{predicted_val:,.0f} is exactly at your monthly budget of ₹{budget_val:,.0f}. "
                "No reduction required — exactly at budget."
            )
        else:
            reduction_status = "No reduction required — within budget"
            suggestions.append(
                f"Forecast consumption{m_str} of ₹{predicted_val:,.0f} is within your monthly budget of ₹{budget_val:,.0f} "
                f"(₹{buffer:,.0f} buffer remaining). No reduction required — within budget."
            )
        combined_potential_savings = 0.0
        remaining_gap = 0.0
        coverage_pct = None
        savings_coverage_label = "Not applicable"
    else:
        suggestions.append(
            f"Forecast consumption{m_str} is ₹{predicted_val:,.0f}. Configure a monthly budget to assess next-month gap and risk."
        )
        combined_potential_savings = 0.0
        remaining_gap = 0.0
        coverage_pct = None
        savings_coverage_label = "Not applicable"
        reduction_status = "Budget not set — configure a monthly budget to evaluate spending"

    suggestions.append(
        "Essential expenses (Healthcare, Education, Utilities, Groceries) are strictly protected and excluded from reduction targets."
    )

    return {
        "target_gap": round(forecast_gap, 2),
        "required_reduction": round(forecast_gap, 2),
        "combined_potential_savings": round(combined_potential_savings, 2),
        "remaining_gap": round(remaining_gap, 2),
        "savings_coverage_pct": coverage_pct,
        "savings_coverage_label": savings_coverage_label,
        "reduction_status": reduction_status,
        "reduction_targets": reduction_targets,
        "suggestions": suggestions,
        "is_over_budget": is_over,
        "predicted_for_month": predicted_for_month,
        "disclaimer": (
            "Illustrative spending optimization guidance based on discretionary expense patterns. "
            "Essential expenses are preserved. These are analytical suggestions, not guaranteed outcomes or mandatory constraints."
        ),
    }


def compute_period_metrics(
    df: pd.DataFrame,
    *,
    selected_month: str | None = None,
    period: str | None = None,
    user_monthly_income: float | None = None,
    user_monthly_budget: float | None = None,
) -> dict[str, Any]:
    prepared = _prepare_df(df)
    months = detect_available_months(prepared)

    scoped_months: list[str] = []
    if selected_month and selected_month in months:
        scoped_months = [selected_month]
        period_label = selected_month
    elif period in {"1m", "1_month"}:
        scoped_months = months[-1:] if months else []
        period_label = scoped_months[0] if scoped_months else "1m"
    elif period in {"3m", "3_months"}:
        scoped_months = months[-3:] if months else []
        period_label = "3_months"
    elif period in {"6m", "6_months"}:
        scoped_months = months[-6:] if months else []
        period_label = "6_months"
    else:
        scoped_months = months
        period_label = "all"

    scope = filter_by_months(prepared, scoped_months) if scoped_months else prepared

    income_val = (
        user_monthly_income
        if user_monthly_income and user_monthly_income > 0
        else None
    )
    budget_val = (
        user_monthly_budget
        if user_monthly_budget and user_monthly_budget > 0
        else None
    )

    if scope.empty:
        empty_tracker = compute_budget_tracker(budget_val, 0.0, month_label=period_label)
        empty_insights = compute_category_insights({}, None, 0.0)
        empty_guidance = compute_spending_guidance(
            {}, None, budget_val, 0.0, month_label=period_label, is_single_month_selected=bool(selected_month)
        )
        return {
            "period_label": period_label,
            "period_selected": period,
            "scoped_months": scoped_months,
            "available_months": months,
            "month_count": len(scoped_months),
            "date_range": None,
            "total_debit": 0.0,
            "total_credit": 0.0,
            "consumption_debit": 0.0,
            "personal_transfers": 0.0,
            "own_account_transfers": 0.0,
            "refunds": 0.0,
            "net_cash_flow": 0.0,
            "category_totals": {},
            "monthly_trend": {},
            "monthly_breakdown": [],
            "budget": budget_val,
            "income": income_val,
            "budget_tracker": empty_tracker,
            "category_insights": empty_insights,
            "spending_guidance": empty_guidance,
            "estimated_savings": None,
            "savings_formula": "user_monthly_income - consumption_debit",
            "budget_risk": None,
            "budget_risk_formula": "consumption_debit > user_monthly_budget",
            "income_source": "user_settings",
            "statement_credits_total": 0.0,
            "month_coverage": [],
            "calendar_span_months": [],
            "missing_months": [],
        }

    debits = scope[scope["direction"].str.lower() == "debit"]
    credits = scope[scope["direction"].str.lower() == "credit"]
    cons_mask = consumption_debit_mask(scope)
    consumption = scope.loc[cons_mask, "amount"]

    total_debit = float(debits["amount"].sum())
    total_credit = float(credits["amount"].sum())
    consumption_debit = float(consumption.sum())

    personal_transfers = float(
        scope[(scope["direction"].str.lower() == "debit") & (scope["category"] == "Personal Transfer")]["amount"].sum()
    )
    own_account_transfers = float(
        scope[(scope["direction"].str.lower() == "debit") & (scope["category"] == "Own Account Transfer")]["amount"].sum()
    )
    refunds = float(
        scope[(scope["direction"].str.lower() == "credit") & (scope["category"] == "Refund")]["amount"].sum()
    )

    cat = (
        scope.loc[cons_mask]
        .groupby("category")["amount"]
        .sum()
        .sort_values(ascending=False)
    )

    monthly_trend: dict[str, float] = {}
    monthly_breakdown: list[dict[str, Any]] = []
    # Build breakdown for scoped months (or all if all selected)
    breakdown_months = scoped_months if (selected_month or period in {"1m", "3m", "6m"}) else months
    for m in breakdown_months:
        m_df = prepared[prepared["month"] == m]
        m_cons = float(m_df.loc[consumption_debit_mask(m_df), "amount"].sum())
        m_debit = float(m_df[m_df["direction"].str.lower() == "debit"]["amount"].sum())
        m_credit = float(m_df[m_df["direction"].str.lower() == "credit"]["amount"].sum())
        monthly_trend[m] = m_cons
        cov = month_coverage(prepared, m)
        monthly_breakdown.append(
            {
                "month": m,
                "consumption_debit": m_cons,
                "total_debit": m_debit,
                "total_credit": m_credit,
                "coverage": cov,
            }
        )

    min_d = scope["txn_date"].min().date().isoformat()
    max_d = scope["txn_date"].max().date().isoformat()

    income_val = user_monthly_income if user_monthly_income and user_monthly_income > 0 else None
    budget_val = user_monthly_budget if user_monthly_budget and user_monthly_budget > 0 else None

    # Monthly income/budget must NEVER be compared against a multi-month total.
    # Estimated savings and budget risk are only calculated when a single month is selected.
    num_months_scoped = len(scoped_months)
    estimated_savings = None
    budget_risk = None
    savings_formula = ""
    budget_risk_formula = ""

    if num_months_scoped == 1:
        if income_val is not None:
            estimated_savings = float(income_val) - consumption_debit
            savings_formula = (
                f"user_monthly_income (₹{income_val:,.0f}) - month consumption_debit (₹{consumption_debit:,.0f}) = ₹{estimated_savings:,.0f}"
            )
        else:
            savings_formula = "Configure monthly income in settings to calculate estimated savings"

        if budget_val is not None:
            budget_risk = "high" if consumption_debit > budget_val else "low"
            budget_risk_formula = (
                f"month consumption_debit (₹{consumption_debit:,.0f}) vs user monthly_budget (₹{budget_val:,.0f})"
            )
        else:
            budget_risk_formula = "Configure monthly budget in settings to calculate budget risk"
    else:
        savings_formula = (
            "Select a single month to calculate estimated savings; multi-month totals are not compared to single-month income."
        )
        budget_risk_formula = (
            "Select a single month to evaluate budget risk; multi-month totals are not compared to single-month budget."
        )

    savings_limitations = (
        "Represents income remaining after tracked eligible consumption only. "
        "Does not account for personal peer transfers, cash outlays, debt repayments, or untracked bank accounts."
    )

    # Identify target month and previous month for 1-to-1 budget tracking & MoM category comparisons
    is_single_month = (num_months_scoped == 1)
    if is_single_month:
        target_budget_month = scoped_months[0]
        target_budget_consumption = consumption_debit
        target_cat_totals = {k: float(v) for k, v in cat.to_dict().items()}
        prev_budget_month = None
        if target_budget_month in months:
            idx = months.index(target_budget_month)
            if idx > 0:
                prev_budget_month = months[idx - 1]
        if prev_budget_month:
            prev_m_df = prepared[prepared["month"] == prev_budget_month]
            prev_cat_totals = (
                prev_m_df.loc[consumption_debit_mask(prev_m_df)]
                .groupby("category")["amount"]
                .sum()
                .to_dict()
            )
        else:
            prev_cat_totals = None
    else:
        target_budget_month = scoped_months[-1] if scoped_months else (months[-1] if months else "")
        if target_budget_month:
            t_df = prepared[prepared["month"] == target_budget_month]
            target_budget_consumption = float(t_df.loc[consumption_debit_mask(t_df), "amount"].sum())
            target_cat_totals = (
                t_df.loc[consumption_debit_mask(t_df)]
                .groupby("category")["amount"]
                .sum()
                .to_dict()
            )
        else:
            target_budget_consumption = 0.0
            target_cat_totals = {}
        prev_budget_month = None
        if target_budget_month in months:
            idx = months.index(target_budget_month)
            if idx > 0:
                prev_budget_month = months[idx - 1]
        if prev_budget_month:
            prev_m_df = prepared[prepared["month"] == prev_budget_month]
            prev_cat_totals = (
                prev_m_df.loc[consumption_debit_mask(prev_m_df)]
                .groupby("category")["amount"]
                .sum()
                .to_dict()
            )
        else:
            prev_cat_totals = None

    budget_tracker = compute_budget_tracker(
        budget_val,
        target_budget_consumption,
        month_label=target_budget_month,
        is_single_month_selected=is_single_month,
    )

    category_insights = compute_category_insights(
        target_cat_totals if is_single_month else {k: float(v) for k, v in cat.to_dict().items()},
        prev_cat_totals,
        total_consumption=target_budget_consumption if is_single_month else consumption_debit,
        comparison_month=prev_budget_month,
    )

    spending_guidance = compute_spending_guidance(
        target_cat_totals if (is_single_month or target_cat_totals) else {k: float(v) for k, v in cat.to_dict().items()},
        prev_cat_totals,
        monthly_budget=budget_val,
        consumption=target_budget_consumption if (is_single_month or target_budget_consumption > 0) else consumption_debit,
        month_label=target_budget_month or "",
        is_single_month_selected=is_single_month,
    )

    span_months: list[str] = []
    missing_months: list[str] = []
    if months:
        start_p = pd.Period(months[0], freq="M")
        end_p = pd.Period(months[-1], freq="M")
        cursor = start_p
        have = set(months)
        while cursor <= end_p:
            key = str(cursor)
            span_months.append(key)
            if key not in have:
                missing_months.append(key)
            cursor += 1

    return {
        "period_label": period_label,
        "period_selected": period,
        "scoped_months": scoped_months,
        "available_months": months,
        "month_count": len(scoped_months),
        "date_range": {"start": min_d, "end": max_d},
        "total_debit": total_debit,
        "total_credit": total_credit,
        "consumption_debit": consumption_debit,
        "personal_transfers": personal_transfers,
        "own_account_transfers": own_account_transfers,
        "refunds": refunds,
        "net_cash_flow": total_credit - total_debit,
        "category_totals": {k: float(v) for k, v in cat.to_dict().items()},
        "monthly_trend": {k: float(v) for k, v in sorted(monthly_trend.items())},
        "monthly_breakdown": monthly_breakdown,
        "budget": budget_val,
        "income": income_val,
        "budget_tracker": budget_tracker,
        "category_insights": category_insights,
        "spending_guidance": spending_guidance,
        "current_month_guidance": spending_guidance,
        "estimated_savings": estimated_savings,
        "estimated_savings_label": "Income Remaining After Tracked Consumption",
        "savings_formula": savings_formula,
        "savings_limitations": savings_limitations,
        "budget_risk": budget_risk,
        "budget_risk_formula": budget_risk_formula,
        "calendar_span_months": span_months,
        "missing_months": missing_months,
        "income_source": "user_settings",
        "statement_credits_total": total_credit,
        "month_coverage": [month_coverage(prepared, m) for m in scoped_months],
        "formulas_documented_in": "backend.services.finance_analytics.FORMULA_DOC",
    }
