"""Tests for Statement Provider Isolation, Preview Workflow, Provider Deduplication,
and Budget Risk Assessment.
"""

from __future__ import annotations

import io
import pytest
from datetime import date

from backend.services.finance_analytics import (
    compute_predicted_budget_impact,
    compute_spending_guidance,
)
from parsers.normalize import ParsedTransaction, ParseResult
from parsers.registry import preview_pdf


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_pdf_preview_does_not_persist(client, monkeypatch):
    """Verify that previewing a statement does NOT write any rows to the transactions table."""
    client.post("/api/auth/register", json={"username": "preview_user", "password": "password123"})
    r = client.post("/api/auth/login", json={"username": "preview_user", "password": "password123"})
    token = r.get_json()["token"]

    # Mock preview_pdf to return sample parsed result
    def mock_preview(stream, provider=None):
        return {
            "provider": provider or "google_pay",
            "transaction_count": 3,
            "date_range": {"start": "2026-03-01", "end": "2026-03-31"},
            "sample_transactions": [
                {"date": "2026-03-01", "merchant": "Swiggy", "amount": 250.0, "direction": "debit"}
            ],
            "ocr_used": False,
            "warnings": [],
        }

    monkeypatch.setattr("backend.routes.transactions.preview_pdf", mock_preview)

    dummy_pdf = io.BytesIO(b"%PDF-1.4 dummy content")
    r_preview = client.post(
        "/api/transactions/import/pdf/preview",
        headers=_auth_headers(token),
        data={"file": (dummy_pdf, "statement.pdf"), "provider": "google_pay"},
        content_type="multipart/form-data",
    )
    assert r_preview.status_code == 200
    preview_json = r_preview.get_json()
    assert preview_json["provider"] == "google_pay"
    assert preview_json["transaction_count"] == 3

    # Check transactions in DB — should be strictly 0
    r_txns = client.get("/api/transactions/", headers=_auth_headers(token))
    assert r_txns.status_code == 200
    assert len(r_txns.get_json()["transactions"]) == 0


def test_provider_filtering_and_isolation(client):
    """Verify that transactions and summaries can be queried and filtered by source provider."""
    client.post("/api/auth/register", json={"username": "provider_user", "password": "password123"})
    r = client.post("/api/auth/login", json={"username": "provider_user", "password": "password123"})
    token = r.get_json()["token"]

    # Manually insert 1 manual transaction
    r_man = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token),
        json={
            "txn_date": "2026-03-10",
            "merchant": "Local Grocery",
            "amount": 500.0,
            "direction": "debit",
            "category": "Groceries",
        },
    )
    assert r_man.status_code == 201

    # Insert transactions with explicit source providers via CSV/service
    from backend.database import get_connection
    from backend.services.transaction_service import import_parsed_transactions

    with get_connection() as conn:
        user_row = conn.execute("SELECT id FROM users WHERE username = 'provider_user'").fetchone()
        user_id = user_row["id"]

        # Add Google Pay transactions
        gpay_result = ParseResult(
            provider="google_pay",
            transactions=[
                ParsedTransaction(
                    txn_date="2026-03-15",
                    txn_time="14:00",
                    merchant="Uber",
                    amount=350.0,
                    direction="debit",
                    upi_reference="UPI-GPAY-001",
                )
            ],
        )
        import_parsed_transactions(conn, user_id, gpay_result, source_type="pdf", filename="gpay.pdf")

        # Add PhonePe transactions
        phonepe_result = ParseResult(
            provider="phonepe",
            transactions=[
                ParsedTransaction(
                    txn_date="2026-03-18",
                    txn_time="16:30",
                    merchant="Zomato",
                    amount=420.0,
                    direction="debit",
                    upi_reference="UPI-PHONEPE-001",
                )
            ],
        )
        import_parsed_transactions(conn, user_id, phonepe_result, source_type="pdf", filename="phonepe.pdf")

    # 1. Query all transactions
    r_all = client.get("/api/transactions/", headers=_auth_headers(token))
    txns_all = r_all.get_json()["transactions"]
    assert len(txns_all) == 3

    # 2. Query Google Pay only
    r_gpay = client.get("/api/transactions/?provider=google_pay", headers=_auth_headers(token))
    txns_gpay = r_gpay.get_json()["transactions"]
    assert len(txns_gpay) == 1
    assert txns_gpay[0]["merchant"] == "Uber"
    assert txns_gpay[0]["source_provider"] == "google_pay"

    # 3. Query PhonePe only
    r_ppe = client.get("/api/transactions/?provider=phonepe", headers=_auth_headers(token))
    txns_ppe = r_ppe.get_json()["transactions"]
    assert len(txns_ppe) == 1
    assert txns_ppe[0]["merchant"] == "Zomato"
    assert txns_ppe[0]["source_provider"] == "phonepe"

    # 4. Query Manual only
    r_man = client.get("/api/transactions/?provider=manual", headers=_auth_headers(token))
    txns_man = r_man.get_json()["transactions"]
    assert len(txns_man) == 1
    assert txns_man[0]["merchant"] == "Local Grocery"

    # 5. Check Summary scoped by provider
    r_sum_gpay = client.get("/api/transactions/summary?provider=google_pay", headers=_auth_headers(token))
    assert r_sum_gpay.status_code == 200
    sum_gpay = r_sum_gpay.get_json()
    assert sum_gpay["consumption_debit"] == 350.0

    r_sum_ppe = client.get("/api/transactions/summary?provider=phonepe", headers=_auth_headers(token))
    assert r_sum_ppe.status_code == 200
    sum_ppe = r_sum_ppe.get_json()
    assert sum_ppe["consumption_debit"] == 420.0


def test_provider_scoped_deduplication(client):
    """Verify that UPI references and fingerprints are scoped per provider, preventing cross-provider collisions."""
    client.post("/api/auth/register", json={"username": "dedup_user", "password": "password123"})
    from backend.database import get_connection
    from backend.services.transaction_service import import_parsed_transactions

    with get_connection() as conn:
        user_row = conn.execute("SELECT id FROM users WHERE username = 'dedup_user'").fetchone()
        user_id = user_row["id"]

        # Common reference used in Google Pay
        gpay_txn = ParsedTransaction(
            txn_date="2026-03-20",
            txn_time=None,
            merchant="Merchant X",
            amount=100.0,
            direction="debit",
            upi_reference="REF12345",
        )
        res1 = import_parsed_transactions(
            conn, user_id, ParseResult(provider="google_pay", transactions=[gpay_txn]), "pdf"
        )
        assert res1["imported"] == 1

        # Re-importing same transaction in Google Pay -> duplicate
        res2 = import_parsed_transactions(
            conn, user_id, ParseResult(provider="google_pay", transactions=[gpay_txn]), "pdf"
        )
        assert res2["duplicate"] == 1
        assert res2["imported"] == 0

        # Importing transaction with same reference under PhonePe -> allowed because source_provider is isolated
        phonepe_txn = ParsedTransaction(
            txn_date="2026-03-20",
            txn_time=None,
            merchant="Merchant X",
            amount=100.0,
            direction="debit",
            upi_reference="REF12345",
        )
        res3 = import_parsed_transactions(
            conn, user_id, ParseResult(provider="phonepe", transactions=[phonepe_txn]), "pdf"
        )
        assert res3["imported"] == 1


def test_budget_risk_assessment_levels():
    """Verify Low, Medium, High Risk classification and Expected Budget Gap calculations."""
    # 1. Low Risk (<= 85% utilization)
    low_risk = compute_predicted_budget_impact(monthly_budget=50000, predicted_expense=40000)
    assert low_risk["risk_level"] == "Low Risk"
    assert low_risk["expected_budget_gap"] == 0.0
    assert low_risk["is_over_budget"] is False

    # 2. Medium Risk (85% to 105% utilization)
    med_risk = compute_predicted_budget_impact(monthly_budget=50000, predicted_expense=46000)
    assert med_risk["risk_level"] == "Medium Risk"
    assert med_risk["expected_budget_gap"] == 0.0
    assert med_risk["is_over_budget"] is False

    # 3. High Risk (> 105% utilization)
    high_risk = compute_predicted_budget_impact(monthly_budget=50000, predicted_expense=58000)
    assert high_risk["risk_level"] == "High Risk"
    assert high_risk["expected_budget_gap"] == 8000.0
    assert high_risk["is_over_budget"] is True

    # 4. Unconfigured / Provisional
    unconf_risk = compute_predicted_budget_impact(monthly_budget=0, predicted_expense=45000)
    assert unconf_risk["risk_level"] == "Unconfigured"
    assert unconf_risk["expected_budget_gap"] == 0.0

    prov_risk = compute_predicted_budget_impact(monthly_budget=50000, predicted_expense=None)
    assert prov_risk["risk_level"] == "Provisional"


def test_spending_guidance_gap_metrics():
    """Verify Required Reduction, Combined Potential Savings, and Remaining Budget Gap math."""
    current_totals = {
        "Shopping": 10000.0,
        "Food & Dining": 8000.0,
        "Entertainment": 4000.0,
        "Groceries": 12000.0,  # Essential
        "Healthcare": 3000.0,  # Essential
    }

    # Case A: Over budget by 6,000 (Budget 31,000, Total 37,000)
    # Discretionary items (Shopping 10k, Food 8k, Ent 4k = 22k) trimmed at 20% = 4,400 savings
    # Remaining gap = 6,000 - 4,400 = 1,600
    guidance = compute_spending_guidance(
        current_cat_totals=current_totals,
        monthly_budget=31000.0,
        predicted_expense=37000.0,
    )

    assert guidance["is_over_budget"] is True
    assert guidance["required_reduction"] == 6000.0
    assert guidance["combined_potential_savings"] == 4400.0
    assert guidance["remaining_gap"] == 1600.0
    assert round(guidance["savings_coverage_pct"], 1) == 73.3

    # Case B: Within budget (Budget 50,000, Total 37,000)
    guidance_ok = compute_spending_guidance(
        current_cat_totals=current_totals,
        monthly_budget=50000.0,
        predicted_expense=37000.0,
    )
    assert guidance_ok["is_over_budget"] is False
    assert guidance_ok["required_reduction"] == 0.0
    assert guidance_ok["remaining_gap"] == 0.0
