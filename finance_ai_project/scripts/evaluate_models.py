"""
Evaluate expense prediction model and merchant classifier on project data.

Run from project root:
  python scripts/evaluate_models.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.categories import CATEGORY_TO_PREDICTION_BUCKET, PREDICTION_CATEGORY_COLUMNS  # noqa: E402
from backend.services.ml_service import classify_merchant  # noqa: E402


def load_expense_training_frame() -> pd.DataFrame:
    path = ROOT / "data" / "final_clean_expenses.xls"
    df = pd.read_csv(path)
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.dropna(subset=["Date"])
    df = df[df["Type"].str.upper() == "DEBIT"]
    df["Month"] = df["Date"].dt.to_period("M").astype(str)
    return df


def build_monthly_matrix(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for month, group in df.groupby("Month"):
        buckets = {c: 0.0 for c in PREDICTION_CATEGORY_COLUMNS}
        for _, row in group.iterrows():
            cat = str(row.get("Category") or "Others")
            bucket = CATEGORY_TO_PREDICTION_BUCKET.get(cat, "Others")
            buckets[bucket] += float(row["Amount"])
        total = sum(buckets.values())
        month_num = pd.Period(month, freq="M").month
        rows.append(
            {
                **buckets,
                "Month_num": month_num,
                "income": 0.0,
                "budget": 0.0,
                "savings": -total,
                "prev_expense": np.nan,
                "total_expense": total,
                "month": month,
            }
        )
    frame = pd.DataFrame(rows).sort_values("month")
    frame["prev_expense"] = frame["total_expense"].shift(1)
    frame["target_next_expense"] = frame["total_expense"].shift(-1)
    return frame.dropna(subset=["prev_expense", "target_next_expense"])


def evaluate_expense_model() -> None:
    model_path = ROOT / "models" / "expense_model_v2.pkl"
    if not model_path.exists():
        print(f"Model not found at {model_path}")
        return
    model = joblib.load(model_path)

    # Evaluate on chronological database pairs first if available
    db_path = ROOT / "data" / "finance.db"
    y_col = "target_next_consumption"
    frame = pd.DataFrame()
    if db_path.exists():
        try:
            from scripts.train_expense_model import build_training_matrix
            frame = build_training_matrix(db_path)
        except Exception:
            pass

    if frame.empty:
        frame = build_monthly_matrix(load_expense_training_frame())
        y_col = "target_next_expense"

    if len(frame) < 2:
        print("Not enough monthly rows to evaluate expense model.")
        return

    feature_names = list(model.feature_names_in_)
    X = frame[feature_names].fillna(0)
    y = frame[y_col]
    preds = model.predict(X)
    baseline = frame["prev_expense"].values

    mae_m = mean_absolute_error(y, preds)
    rmse_m = float(np.sqrt(mean_squared_error(y, preds)))
    r2_m = r2_score(y, preds)
    mae_b = mean_absolute_error(y, baseline)
    improvement = (mae_b - mae_m) / mae_b * 100.0 if mae_b > 0 else 0.0

    print("=== Expense prediction model (next-month, chronological pairs) ===")
    print(f"Samples: {len(frame)}")
    print(f"In-Sample MAE: {mae_m:.2f}")
    print(f"In-Sample RMSE: {rmse_m:.2f}")
    print(f"In-Sample R2: {r2_m:.4f}")
    print(f"Baseline MAE (prev month): {mae_b:.2f}")
    print(f"In-Sample MAE Improvement over Baseline: {improvement:.1f}%")

    meta_path = ROOT / "models" / "expense_model_v2_metadata.json"
    if meta_path.exists():
        import json
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        if "walk_forward_out_of_sample_mae" in meta:
            print("\n=== Chronological Walk-Forward Cross-Validation (Out-of-Sample) ===")
            print(f"Walk-Forward Model MAE: {meta['walk_forward_out_of_sample_mae']:.2f}")
            print(f"Walk-Forward Baseline MAE: {meta['walk_forward_baseline_mae']:.2f}")
            print(f"Walk-Forward Generalization Improvement: {meta['walk_forward_improvement_pct']:.1f}%")
            print(f"Validation Methodology: {meta.get('validation_methodology', 'N/A')}")


def evaluate_classifier() -> None:
    df = load_expense_training_frame()
    labeled = df[df["Category"].notna() & (df["Category"] != "Others")]
    if labeled.empty:
        print("No labeled non-Others rows for classifier evaluation.")
        return
    y_true = labeled["Category"].astype(str).values
    y_pred = []
    confidences = []
    for desc in labeled["Details"].astype(str):
        cat, conf = classify_merchant(desc)
        y_pred.append(cat)
        if conf is not None:
            confidences.append(conf)
    acc = (y_true == np.array(y_pred)).mean()
    print("=== Merchant classifier (non-Others labeled subset) ===")
    print(f"Samples: {len(labeled)}")
    print(f"Accuracy: {acc:.3f}")
    if confidences:
        print(f"Mean max probability: {float(np.mean(confidences)):.3f}")


if __name__ == "__main__":
    evaluate_expense_model()
    evaluate_classifier()
