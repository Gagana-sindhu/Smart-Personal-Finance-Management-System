from __future__ import annotations

import io

import pandas as pd
from flask import Blueprint, jsonify, request

from backend.database import fetch_one, get_connection
from backend.routes.auth import _extract_token
from backend.services.auth_service import AuthError, resolve_user
from backend.services.csv_import import preview_csv, read_csv_bytes
from backend.services.transaction_service import (
    create_manual_transaction,
    dashboard_summary,
    delete_transaction,
    get_user_category_budgets,
    get_user_imports,
    get_user_transactions,
    import_csv_transactions,
    import_parsed_transactions,
    reclassify_user_transactions,
    set_user_budget,
    set_user_category_budgets,
    update_transaction,
    upsert_category_correction,
)
from config.settings import settings
from parsers.registry import parse_pdf, parse_statement_text, preview_pdf

transactions_bp = Blueprint("transactions", __name__)


def _auth_user(conn):
    return resolve_user(conn, _extract_token())


@transactions_bp.get("/")
def list_transactions():
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            raw_imp = request.args.get("import_id")
            imp_id = int(raw_imp) if raw_imp and raw_imp.isdigit() else None
            df = get_user_transactions(
                conn,
                user_id,
                start_date=request.args.get("start_date"),
                end_date=request.args.get("end_date"),
                direction=request.args.get("direction"),
                category=request.args.get("category"),
                search=request.args.get("search"),
                source_provider=request.args.get("provider") or request.args.get("source_provider"),
                source_import_id=imp_id,
            )
        return jsonify({"transactions": df.to_dict(orient="records")})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@transactions_bp.get("/summary")
def summary():
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            raw_imp = request.args.get("import_id")
            imp_id = int(raw_imp) if raw_imp and raw_imp.isdigit() else None
            data = dashboard_summary(
                conn,
                user_id,
                selected_month=request.args.get("month"),
                period=request.args.get("period"),
                source_provider=request.args.get("provider") or request.args.get("source_provider"),
                source_import_id=imp_id,
            )
        return jsonify(data)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@transactions_bp.get("/imports")
def list_imports_route():
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            imports = get_user_imports(conn, user_id)
        return jsonify({"imports": imports})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@transactions_bp.post("/recategorize")
def recategorize():
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            res = reclassify_user_transactions(conn, user_id)
        return jsonify({"message": "recategorized", **res})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@transactions_bp.get("/budget")
def get_budget():
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            row = fetch_one(
                conn,
                "SELECT monthly_income, monthly_budget FROM user_budgets WHERE user_id = ?",
                (user_id,),
            )
            cat_budgets = get_user_category_budgets(conn, user_id)
            income = float(row["monthly_income"]) if row else 0.0
            budget_val = float(row["monthly_budget"]) if row else 0.0
        return jsonify({
            "monthly_income": income,
            "monthly_budget": budget_val,
            "category_budgets": cat_budgets,
        })
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@transactions_bp.post("/budget")
def budget():
    data = request.get_json(silent=True) or {}
    try:
        income = float(data.get("monthly_income", 0))
        budget_val = float(data.get("monthly_budget", 0))
        cat_budgets = data.get("category_budgets")
        with get_connection() as conn:
            user_id = _auth_user(conn)
            set_user_budget(conn, user_id, income, budget_val)
            if cat_budgets is not None and isinstance(cat_budgets, dict):
                set_user_category_budgets(conn, user_id, cat_budgets, overall_budget=budget_val)
        return jsonify({"message": "budget_updated"})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400


@transactions_bp.post("/manual")
def manual():
    data = request.get_json(silent=True) or {}
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            txn_id = create_manual_transaction(
                conn,
                user_id,
                txn_date=data["txn_date"],
                merchant=data.get("merchant", "Manual expense"),
                amount=float(data["amount"]),
                direction=data.get("direction", "debit"),
                category=data.get("category"),
                source_provider=data.get("source_provider", "manual"),
            )
        return jsonify({"id": txn_id, "transaction": {"id": txn_id}}), 201
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except KeyError as exc:
        return jsonify({"error": f"Missing field: {exc.args[0]}"}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@transactions_bp.patch("/<int:txn_id>")
def patch(txn_id: int):
    data = request.get_json(silent=True) or {}
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            update_transaction(conn, user_id, txn_id, data)
        return jsonify({"message": "updated"})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except LookupError:
        return jsonify({"error": "Transaction not found"}), 404


@transactions_bp.delete("/<int:txn_id>")
def remove(txn_id: int):
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            delete_transaction(conn, user_id, txn_id)
        return jsonify({"message": "deleted"})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except LookupError:
        return jsonify({"error": "Transaction not found"}), 404


@transactions_bp.post("/category-correction")
def category_correction():
    data = request.get_json(silent=True) or {}
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            upsert_category_correction(
                conn, user_id, data["merchant"], data["category"]
            )
        return jsonify({"message": "saved"})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except KeyError as exc:
        return jsonify({"error": f"Missing field: {exc.args[0]}"}), 400


@transactions_bp.post("/import/pdf/preview")
def preview_pdf_route():
    if "file" not in request.files:
        return jsonify({"error": "file is required"}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400
    data = file.read()
    if len(data) > settings.max_upload_bytes:
        return jsonify({"error": "File exceeds upload limit"}), 413
    provider_hint = request.form.get("provider")
    try:
        with get_connection() as conn:
            _auth_user(conn)
            preview_data = preview_pdf(io.BytesIO(data), provider=provider_hint)
        return jsonify(preview_data)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422


@transactions_bp.post("/import/pdf")
def import_pdf():
    if "file" not in request.files:
        return jsonify({"error": "file is required"}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400
    data = file.read()
    if len(data) > settings.max_upload_bytes:
        return jsonify({"error": "File exceeds upload limit"}), 413
    provider_hint = request.form.get("provider")
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            parsed = parse_pdf(io.BytesIO(data), provider=provider_hint)
            summary = import_parsed_transactions(
                conn, user_id, parsed, "pdf", file.filename
            )
        return jsonify(summary)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422


@transactions_bp.post("/import/csv/preview")
def preview_csv_route():
    if "file" not in request.files:
        return jsonify({"error": "file is required"}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400
    data = file.read()
    if len(data) > settings.max_upload_bytes:
        return jsonify({"error": "File exceeds upload limit"}), 413
    try:
        with get_connection() as conn:
            _auth_user(conn)
            preview_data = preview_csv(data, filename=file.filename)
        return jsonify(preview_data)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except Exception as exc:
        return jsonify({"error": str(exc)}), 422


@transactions_bp.post("/import/csv")
def import_csv():
    if "file" not in request.files:
        return jsonify({"error": "file is required"}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400
    data = file.read()
    if len(data) > settings.max_upload_bytes:
        return jsonify({"error": "File exceeds upload limit"}), 413
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            summary = import_csv_transactions(conn, user_id, data, file.filename)
        return jsonify(summary)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except Exception as exc:
        return jsonify({"error": str(exc)}), 422


@transactions_bp.post("/import/text")
def import_text_debug():
    """Parse statement text (used in tests / diagnostics)."""
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    try:
        with get_connection() as conn:
            user_id = _auth_user(conn)
            parsed = parse_statement_text(text)
            summary = import_parsed_transactions(conn, user_id, parsed, "text")
        return jsonify(summary)
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
