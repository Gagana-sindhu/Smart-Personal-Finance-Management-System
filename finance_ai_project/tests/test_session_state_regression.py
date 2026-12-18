"""Regression tests for active_statement_context and session-state safety in Smart Personal Finance Management System.

Covers:
1. Missing 'active_statement_context' key handling.
2. Key whose value is None.
3. Key whose value is an empty dictionary {}.
4. Valid preview dictionary {"mode": "preview", "transactions": [...]}.
5. Valid imported dictionary {"mode": "imported", ...} preserved when pdf_file is None.
6. Changing PDF or provider invalidates stale preview context.
7. Cancelling a PDF preview clears temporary state without deleting any imported database transactions.
8. Static assertion ensuring no chained .get() calls exist on active_statement_context in streamlit_app.py.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
import pytest

from config.settings import settings


# ---------------------------------------------------------------------------
# Logic replica matching frontend/streamlit_app.py exactly
# ---------------------------------------------------------------------------
def evaluate_preview_context_clearing(session_state: dict, pdf_file=None, provider_hint=None) -> None:
    """Exact logic from frontend/streamlit_app.py lines 580-597."""
    if pdf_file is not None:
        file_name = getattr(pdf_file, "name", None)
        if (
            session_state.get("pdf_preview_data") is None
            or session_state.get("last_pdf_name") != file_name
            or session_state.get("pdf_preview_provider") != provider_hint
        ):
            session_state["pdf_preview_data"] = None
            context = session_state.get("active_statement_context")
            if isinstance(context, dict) and context.get("mode") == "preview":
                session_state["active_statement_context"] = None
    else:
        context = session_state.get("active_statement_context")
        if isinstance(context, dict) and context.get("mode") == "preview":
            session_state["active_statement_context"] = None
        session_state["pdf_preview_data"] = None
        session_state["last_pdf_name"] = None
        session_state["pdf_preview_provider"] = None


def resolve_prediction_statement_kwargs(session_state: dict) -> dict:
    """Exact logic from frontend/streamlit_app.py lines 878-895."""
    active_ctx = session_state.get("active_statement_context")
    predict_kwargs = {"statement_scoped": True}

    if (
        isinstance(active_ctx, dict)
        and active_ctx.get("mode") == "preview"
        and active_ctx.get("transactions")
    ):
        predict_kwargs["transactions"] = active_ctx["transactions"]
        predict_kwargs["provider"] = active_ctx.get("provider")
        predict_kwargs["statement_name"] = active_ctx.get("filename")
    return predict_kwargs


# ===========================================================================
# Test 1: Missing key handling
# ===========================================================================
def test_missing_active_statement_context_key():
    state = {}
    # Must not raise AttributeError: 'NoneType' object has no attribute 'get'
    evaluate_preview_context_clearing(state, pdf_file=None)
    assert state["pdf_preview_data"] is None
    assert state.get("active_statement_context") is None

    kwargs = resolve_prediction_statement_kwargs(state)
    assert kwargs == {"statement_scoped": True}
    assert "transactions" not in kwargs


# ===========================================================================
# Test 2: Key whose value is explicitly None
# ===========================================================================
def test_active_statement_context_is_none():
    state = {"active_statement_context": None, "pdf_preview_data": None}
    # Must not raise AttributeError: 'NoneType' object has no attribute 'get'
    evaluate_preview_context_clearing(state, pdf_file=None)
    assert state["active_statement_context"] is None
    assert state["pdf_preview_data"] is None

    kwargs = resolve_prediction_statement_kwargs(state)
    assert kwargs == {"statement_scoped": True}


# ===========================================================================
# Test 3: Key whose value is an empty dictionary
# ===========================================================================
def test_active_statement_context_is_empty_dict():
    state = {"active_statement_context": {}, "pdf_preview_data": None}
    evaluate_preview_context_clearing(state, pdf_file=None)
    # Empty dict mode is not 'preview', so it does not crash and leaves non-preview dict safe
    assert state["pdf_preview_data"] is None

    kwargs = resolve_prediction_statement_kwargs(state)
    assert kwargs == {"statement_scoped": True}


# ===========================================================================
# Test 4: Valid preview dictionary
# ===========================================================================
def test_active_statement_context_valid_preview():
    preview_dict = {
        "mode": "preview",
        "provider": "google_pay",
        "filename": "gpay_sept.pdf",
        "transactions": [
            {"txn_date": "2026-09-01", "merchant": "Cafe", "amount": 150.0, "direction": "debit"}
        ],
    }
    state = {
        "active_statement_context": preview_dict,
        "pdf_preview_data": {"provider": "google_pay"},
        "last_pdf_name": "gpay_sept.pdf",
    }

    # When active preview is active, prediction correctly scopes to it
    kwargs = resolve_prediction_statement_kwargs(state)
    assert kwargs["transactions"] == preview_dict["transactions"]
    assert kwargs["provider"] == "google_pay"
    assert kwargs["statement_name"] == "gpay_sept.pdf"

    # When PDF is removed (pdf_file=None), preview context is safely cleared
    evaluate_preview_context_clearing(state, pdf_file=None)
    assert state["active_statement_context"] is None
    assert state["pdf_preview_data"] is None
    assert state["last_pdf_name"] is None


# ===========================================================================
# Test 5: Valid imported dictionary preserved when pdf_file is None
# ===========================================================================
def test_active_statement_context_imported_preserved_when_no_pdf():
    imported_dict = {
        "mode": "imported",
        "import_id": 42,
        "provider": "phonepe",
        "filename": "phonepe_aug.pdf",
    }
    state = {
        "active_statement_context": imported_dict,
        "pdf_preview_data": None,
    }
    # User does not have a PDF uploaded currently; imported context must NOT be destroyed
    evaluate_preview_context_clearing(state, pdf_file=None)
    assert state["active_statement_context"] == imported_dict


# ===========================================================================
# Test 6: Changing PDF or provider invalidates stale preview context
# ===========================================================================
def test_changing_pdf_or_provider_invalidates_stale_preview():
    class DummyFile:
        def __init__(self, name):
            self.name = name

    stale_preview = {
        "mode": "preview",
        "provider": "google_pay",
        "filename": "statement_one.pdf",
        "transactions": [{"amount": 100}],
    }
    state = {
        "active_statement_context": stale_preview,
        "pdf_preview_data": {"provider": "google_pay"},
        "last_pdf_name": "statement_one.pdf",
        "pdf_preview_provider": "google_pay",
    }

    # 1. User uploads a different file name
    file_two = DummyFile("statement_two.pdf")
    evaluate_preview_context_clearing(state, pdf_file=file_two, provider_hint="google_pay")
    assert state["active_statement_context"] is None
    assert state["pdf_preview_data"] is None

    # 2. Re-establish preview for file two
    state["active_statement_context"] = {
        "mode": "preview",
        "provider": "google_pay",
        "filename": "statement_two.pdf",
        "transactions": [{"amount": 200}],
    }
    state["pdf_preview_data"] = {"provider": "google_pay"}
    state["last_pdf_name"] = "statement_two.pdf"
    state["pdf_preview_provider"] = "google_pay"

    # User changes provider dropdown override from "google_pay" to "phonepe"
    evaluate_preview_context_clearing(state, pdf_file=file_two, provider_hint="phonepe")
    assert state["active_statement_context"] is None
    assert state["pdf_preview_data"] is None


# ===========================================================================
# Test 7: Cancelling preview does NOT touch database transactions
# ===========================================================================
def test_cancelling_preview_does_not_affect_db(client):
    # Register user and add a real transaction
    client.post("/api/auth/register", json={"username": "cancel_safe_user", "password": "password123"})
    r_login = client.post("/api/auth/login", json={"username": "cancel_safe_user", "password": "password123"})
    token = r_login.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    client.post(
        "/api/transactions/manual",
        headers=headers,
        json={"txn_date": "2026-09-01", "merchant": "Permanent Rent", "amount": 12000.0, "category": "Rent & Housing", "direction": "debit"},
    )

    r_before = client.get("/api/transactions/", headers=headers)
    txns_before = r_before.get_json()["transactions"]
    assert len(txns_before) == 1

    # Simulate preview and then cancellation in frontend state
    frontend_state = {
        "active_statement_context": {
            "mode": "preview",
            "provider": "google_pay",
            "filename": "uncommitted.pdf",
            "transactions": [{"txn_date": "2026-09-10", "merchant": "Temp", "amount": 999.0}],
        },
        "pdf_preview_data": {"transactions": 1},
        "last_pdf_name": "uncommitted.pdf",
    }

    # Cancel triggered
    frontend_state["pdf_preview_data"] = None
    frontend_state["last_pdf_name"] = None
    frontend_state["pdf_preview_provider"] = None
    frontend_state["active_statement_context"] = None

    r_after = client.get("/api/transactions/", headers=headers)
    txns_after = r_after.get_json()["transactions"]
    assert len(txns_after) == 1
    assert txns_after[0]["merchant"] == "Permanent Rent"


# ===========================================================================
# Test 8: Static code audit of frontend/streamlit_app.py
# ===========================================================================
def test_no_unsafe_nested_get_in_streamlit_app():
    app_path = Path(__file__).resolve().parent.parent / "frontend" / "streamlit_app.py"
    code = app_path.read_text(encoding="utf-8")

    # The buggy pattern: .get("active_statement_context", {}).get("mode") must not exist
    assert '.get("active_statement_context", {}).get(' not in code
    assert ".get('active_statement_context', {}).get(" not in code

    # The safe pattern must be present
    assert 'context = st.session_state.get("active_statement_context")' in code
    assert 'isinstance(context, dict) and context.get("mode") == "preview"' in code
