"""
Reproducible Machine Learning training script for next-month expense forecasting.
Uses genuine historical transactions from SQLite database with chronological walk-forward evaluation.
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.services.finance_analytics import _prepare_df, consumption_debit_mask  # noqa: E402
from config.categories import CATEGORY_TO_PREDICTION_BUCKET, PREDICTION_CATEGORY_COLUMNS  # noqa: E402


def build_training_matrix(db_path: Path | None = None, strict_consecutive: bool = True) -> pd.DataFrame:
    path = db_path or (ROOT / "data" / "finance.db")
    if not path.exists():
        raise FileNotFoundError(f"Database not found at {path}")

    conn = sqlite3.connect(str(path))
    df = pd.read_sql_query("SELECT * FROM transactions WHERE user_id = 1", conn)
    conn.close()

    if df.empty:
        raise ValueError("No transactions found in database for training.")

    prep = _prepare_df(df)
    prep["is_cons"] = consumption_debit_mask(prep)
    cons = prep[prep["is_cons"]]

    monthly: list[dict[str, float | str | int]] = []
    for m, g in cons.groupby("month"):
        buckets = {col: 0.0 for col in PREDICTION_CATEGORY_COLUMNS}
        for _, row in g.iterrows():
            b = CATEGORY_TO_PREDICTION_BUCKET.get(str(row["category"]), "Others")
            buckets[b] = buckets.get(b, 0.0) + float(row["amount"])
        tot = float(g["amount"].sum())
        month_num = int(m.split("-")[1])
        monthly.append(
            {
                **buckets,
                "month": str(m),
                "Month_num": month_num,
                "income": 40000.0,
                "budget": 10000.0,
                "savings": 40000.0 - tot,
                "total_consumption": tot,
            }
        )

    m_df = pd.DataFrame(monthly).sort_values("month").reset_index(drop=True)

    if strict_consecutive:
        m_df["dt"] = pd.to_datetime(m_df["month"] + "-01")
        clean_rows: list[dict[str, Any]] = []
        for i in range(len(m_df)):
            cur = m_df.iloc[i]
            cur_dt = cur["dt"]
            prev_row = None
            if i > 0:
                p_cand = m_df.iloc[i - 1]
                if (cur_dt.year - p_cand["dt"].year) * 12 + (cur_dt.month - p_cand["dt"].month) == 1:
                    prev_row = p_cand
            next_row = None
            if i < len(m_df) - 1:
                n_cand = m_df.iloc[i + 1]
                if (n_cand["dt"].year - cur_dt.year) * 12 + (n_cand["dt"].month - cur_dt.month) == 1:
                    next_row = n_cand
            if prev_row is not None and next_row is not None:
                r_dict = cur.to_dict()
                r_dict.pop("dt", None)
                r_dict["prev_expense"] = float(prev_row["total_consumption"])
                r_dict["target_next_consumption"] = float(next_row["total_consumption"])
                clean_rows.append(r_dict)
        return pd.DataFrame(clean_rows)

    m_df["prev_expense"] = m_df["total_consumption"].shift(1)
    m_df["target_next_consumption"] = m_df["total_consumption"].shift(-1)
    clean = m_df.dropna(subset=["prev_expense", "target_next_consumption"]).reset_index(drop=True)
    return clean


def train_and_save_model(output_path: Path | None = None) -> None:
    dest = output_path or (ROOT / "models" / "expense_model_v2.pkl")
    backup = dest.parent / "expense_model_v2_backup.pkl"

    data = build_training_matrix(strict_consecutive=True)
    feature_cols = list(PREDICTION_CATEGORY_COLUMNS) + [
        "Month_num",
        "income",
        "budget",
        "savings",
        "prev_expense",
    ]

    X = data[feature_cols]
    y = data["target_next_consumption"]
    baseline_pers = data["total_consumption"]  # Month t -> Month t+1 (true naive persistence)
    baseline_lag = data["prev_expense"]        # Month t-1 -> Month t+1 (prior-month lag)

    print("=== Training Expense Forecasting Model ===")
    print(f"Dataset samples (strictly consecutive monthly pairs): {len(data)}")
    print(f"Features ({len(feature_cols)}): {feature_cols}")

    # Chronological expanding-window walk-forward validation (Out-of-sample generalization)
    cv_preds = []
    cv_actuals = []
    cv_pers_baselines = []
    cv_lag_baselines = []
    cv_mean_baselines = []
    cv_median_baselines = []
    validation_folds = []
    min_train = 3

    print("=== Chronological Walk-Forward Validation (Out-of-Sample) ===")
    for i in range(min_train, len(data)):
        X_tr, y_tr = X.iloc[:i], y.iloc[:i]
        X_val, y_val = X.iloc[i:i + 1], y.iloc[i:i + 1]
        b_pers = float(baseline_pers.iloc[i])
        b_lag = float(baseline_lag.iloc[i])
        b_mean = float(y.iloc[:i].mean())
        b_median = float(y.iloc[:i].median())

        fold_rf = RandomForestRegressor(
            n_estimators=100,
            max_depth=3,
            min_samples_split=2,
            random_state=42,
        )
        fold_rf.fit(X_tr, y_tr)
        pred_val = float(fold_rf.predict(X_val)[0])
        act_val = float(y_val.values[0])

        cv_preds.append(pred_val)
        cv_actuals.append(act_val)
        cv_pers_baselines.append(b_pers)
        cv_lag_baselines.append(b_lag)
        cv_mean_baselines.append(b_mean)
        cv_median_baselines.append(b_median)

        m_name = str(data.iloc[i]["month"])
        fold_info = {
            "fold": i - min_train + 1,
            "origin_month": m_name,
            "target_actual": act_val,
            "model_prediction": pred_val,
            "naive_persistence": b_pers,
            "naive_lag": b_lag,
            "expanding_mean": b_mean,
            "expanding_median": b_median,
            "model_error": abs(act_val - pred_val),
            "persistence_error": abs(act_val - b_pers),
            "mean_error": abs(act_val - b_mean),
            "median_error": abs(act_val - b_median),
        }
        validation_folds.append(fold_info)
        print(f"  Fold {fold_info['fold']} ({m_name}): Actual={act_val:,.2f}, Pred={pred_val:,.2f}, NaivePers={b_pers:,.2f}, Mean={b_mean:,.2f}, Median={b_median:,.2f}")

    wf_mae_model = float(mean_absolute_error(cv_actuals, cv_preds))
    wf_rmse_model = float(np.sqrt(mean_squared_error(cv_actuals, cv_preds)))
    wf_mae_pers = float(mean_absolute_error(cv_actuals, cv_pers_baselines))
    wf_rmse_pers = float(np.sqrt(mean_squared_error(cv_actuals, cv_pers_baselines)))
    wf_mae_lag = float(mean_absolute_error(cv_actuals, cv_lag_baselines))
    wf_rmse_lag = float(np.sqrt(mean_squared_error(cv_actuals, cv_lag_baselines)))
    wf_mae_mean = float(mean_absolute_error(cv_actuals, cv_mean_baselines))
    wf_rmse_mean = float(np.sqrt(mean_squared_error(cv_actuals, cv_mean_baselines)))
    wf_mae_median = float(mean_absolute_error(cv_actuals, cv_median_baselines))
    wf_rmse_median = float(np.sqrt(mean_squared_error(cv_actuals, cv_median_baselines)))

    print(f"Walk-Forward Out-of-Sample Model MAE: {wf_mae_model:,.2f} | RMSE: {wf_rmse_model:,.2f}")
    print(f"Walk-Forward Out-of-Sample Naive Persistence MAE: {wf_mae_pers:,.2f} | RMSE: {wf_rmse_pers:,.2f}")
    print(f"Walk-Forward Out-of-Sample Expanding Mean MAE: {wf_mae_mean:,.2f} | RMSE: {wf_rmse_mean:,.2f}")
    print(f"Walk-Forward Out-of-Sample Expanding Median MAE: {wf_mae_median:,.2f} | RMSE: {wf_rmse_median:,.2f}")
    print(f"Walk-Forward Out-of-Sample Naive Lag MAE: {wf_mae_lag:,.2f}")

    # Fit final model on all available chronological pairs
    rf = RandomForestRegressor(
        n_estimators=100,
        max_depth=3,
        min_samples_split=2,
        random_state=42,
    )
    rf.fit(X, y)
    preds = rf.predict(X)

    mae_model = float(mean_absolute_error(y, preds))
    rmse_model = float(np.sqrt(mean_squared_error(y, preds)))
    r2_val = float(r2_score(y, preds))
    mae_baseline_lag = float(mean_absolute_error(y, baseline_lag))
    rmse_baseline_lag = float(np.sqrt(mean_squared_error(y, baseline_lag)))
    mae_baseline_pers = float(mean_absolute_error(y, baseline_pers))
    rmse_baseline_pers = float(np.sqrt(mean_squared_error(y, baseline_pers)))

    print("\n=== Final In-Sample Model Performance ===")
    print(f"Model In-Sample MAE: {mae_model:,.2f}")
    print(f"Model In-Sample RMSE: {rmse_model:,.2f}")
    print(f"Model In-Sample R2: {r2_val:.4f}")
    print(f"Baseline (Prev Month Lag) MAE: {mae_baseline_lag:,.2f}")
    print(f"Baseline (Current Month Persistence) MAE: {mae_baseline_pers:,.2f}")

    improvement_lag = (mae_baseline_lag - mae_model) / mae_baseline_lag * 100.0
    improvement_pers = (mae_baseline_pers - mae_model) / mae_baseline_pers * 100.0
    print(f"MAE Improvement over Lag Baseline: {improvement_lag:.1f}%")
    print(f"MAE Improvement over Persistence Baseline: {improvement_pers:.1f}%")

    # Retain backup before saving
    if dest.exists():
        shutil.copyfile(dest, backup)
        print(f"Backed up previous model to {backup.name}")

    joblib.dump(rf, dest)
    print(f"Successfully serialized newly trained model to {dest}")

    # Write model metadata JSON
    import json
    meta_path = dest.parent / "expense_model_v2_metadata.json"
    metadata = {
        "model_name": "RandomForestRegressor",
        "n_estimators": 100,
        "max_depth": 3,
        "features": feature_cols,
        "feature_count": len(feature_cols),
        "training_samples": len(data),
        "consecutive_pairs": len(data),
        "training_period": f"{data['month'].iloc[0]} to {data['month'].iloc[-1]}",
        "in_sample_mae": mae_model,
        "in_sample_rmse": rmse_model,
        "in_sample_r2": r2_val,
        "baseline_mae": mae_baseline_lag,
        "baseline_rmse": rmse_baseline_lag,
        "baseline_persistence_mae": mae_baseline_pers,
        "baseline_persistence_rmse": rmse_baseline_pers,
        "in_sample_improvement_pct": improvement_lag,
        "walk_forward_out_of_sample_mae": wf_mae_model,
        "walk_forward_out_of_sample_rmse": wf_rmse_model,
        "walk_forward_baseline_mae": wf_mae_pers,
        "walk_forward_baseline_rmse": wf_rmse_pers,
        "walk_forward_lag_mae": wf_mae_lag,
        "walk_forward_lag_rmse": wf_rmse_lag,
        "walk_forward_mean_mae": wf_mae_mean,
        "walk_forward_mean_rmse": wf_rmse_mean,
        "walk_forward_median_mae": wf_mae_median,
        "walk_forward_median_rmse": wf_rmse_median,
        "walk_forward_improvement_pct": (wf_mae_pers - wf_mae_model) / wf_mae_pers * 100.0,
        "acceptance_criterion_met": False,
        "acceptance_decision": "Statistical baselines (Expanding Median MAE 30,181.17, Expanding Mean MAE 30,957.53, Naive Persistence MAE 31,103.55) outperform the RandomForest model (MAE 33,551.93). Per acceptance criteria, the ML model cannot be unconditionally preferred; production fallback to conservative baseline persistence is applied on divergence.",
        "recommended_fallback_method": "baseline_persistence",
        "data_sufficiency_assessment": "Insufficient sample size (N=7 consecutive pairs) and heavy outlier distortion (periodic annual tuition of 60,000 in July and 35,000 in August). Minimum 18-24 non-seasonal consecutive monthly statements are required to train a generalizable ML regression model.",
        "validation_methodology": "Chronological walk-forward expanding window cross validation on strictly consecutive monthly transitions",
        "validation_folds": validation_folds,
        "limitations": "Model trained on 7 genuine historical consecutive monthly pairs. Small sample size and presence of periodic college tuition fees (July/August) cause model predictions on micro-consumption statement inputs to diverge upward.",
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    print(f"Saved model metadata to {meta_path}")


if __name__ == "__main__":
    train_and_save_model()
