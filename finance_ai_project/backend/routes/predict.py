import pandas as pd
from flask import Blueprint, jsonify, request

from backend.database import fetch_one, get_connection
from backend.routes.auth import _extract_token
from backend.services.auth_service import AuthError, resolve_user
from backend.services.ml_service import ModelLoadError, PredictionError, predict_next_month_expense
from backend.services.transaction_service import get_user_transactions

predict_bp = Blueprint("predict", __name__)


@predict_bp.post("/")
def predict():
    data = request.get_json(silent=True) or {}
    token = _extract_token()
    try:
        with get_connection() as conn:
            user_id = resolve_user(conn, token)
            income = float(data.get("income") or 0)
            budget = float(data.get("budget") or 0)
            target_month = data.get("target_month")
            provider = data.get("provider")
            import_id = data.get("import_id")
            start_date = data.get("start_date")
            end_date = data.get("end_date")
            statement_name = data.get("statement_name")
            statement_scoped = bool(data.get("statement_scoped", False))
            raw_txns = data.get("transactions")

            if raw_txns and isinstance(raw_txns, list):
                # Statement-scoped in-memory transactions (e.g. from preview or statement upload)
                df = pd.DataFrame(raw_txns)
                if not df.empty:
                    if "category" not in df.columns:
                        df["category"] = "Uncategorized"
                    if "direction" not in df.columns:
                        df["direction"] = "debit"
                    if "amount" not in df.columns:
                        df["amount"] = 0.0
                    if "source_provider" not in df.columns and provider:
                        df["source_provider"] = provider
                statement_scoped = True
            elif import_id is not None:
                if not statement_name or not provider:
                    ih_meta = fetch_one(
                        conn,
                        "SELECT filename, provider FROM import_history WHERE id = ? AND user_id = ?",
                        (int(import_id), user_id),
                    )
                    if ih_meta:
                        ih_m_d = dict(ih_meta)
                        statement_name = statement_name or ih_m_d.get("filename")
                        if not provider and ih_m_d.get("provider"):
                            provider = ih_m_d.get("provider")
                df = get_user_transactions(
                    conn,
                    user_id,
                    source_import_id=int(import_id),
                )
                statement_scoped = True
            elif provider and provider.lower() not in {"all", "all providers", "none", ""}:
                df = get_user_transactions(
                    conn,
                    user_id,
                    source_provider=provider,
                    start_date=start_date,
                    end_date=end_date,
                )
                statement_scoped = True
            elif start_date or end_date:
                df = get_user_transactions(
                    conn,
                    user_id,
                    start_date=start_date,
                    end_date=end_date,
                )
                statement_scoped = True
            else:
                df = get_user_transactions(conn, user_id)

            period_hint = None
            if start_date and end_date:
                period_hint = f"{start_date} to {end_date}"
            elif start_date:
                period_hint = start_date[:7]
            elif not df.empty and "txn_date" in df.columns:
                t_dates = df["txn_date"].dropna().astype(str).sort_values()
                if not t_dates.empty:
                    d_min = t_dates.iloc[0][:10]
                    d_max = t_dates.iloc[-1][:10]
                    period_hint = d_min[:7] if d_min[:7] == d_max[:7] else f"{d_min} to {d_max}"

            if not provider and not df.empty and "source_provider" in df.columns:
                p_series = df["source_provider"].dropna().astype(str)
                if not p_series.empty:
                    provider = p_series.iloc[0]

            result = predict_next_month_expense(
                df,
                income,
                budget,
                target_month=target_month,
                provider=provider,
                statement_name=statement_name,
                statement_period=period_hint,
                statement_scoped=statement_scoped,
            )
        return jsonify(result)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid numeric fields"}), 400
    except PredictionError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except ModelLoadError as exc:
        return jsonify({"error": str(exc)}), 503
