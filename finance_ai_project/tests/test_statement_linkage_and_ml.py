from __future__ import annotations

import io
from pathlib import Path
import pytest

from parsers.registry import parse_pdf
from backend.database import get_connection
from backend.services.transaction_service import (
    get_user_imports,
    get_user_transactions,
    dashboard_summary,
    import_parsed_transactions,
)
from backend.services.ml_service import predict_next_month_expense

REAL_GPAY_FEB_PATH = Path(r"C:\Users\p.gagana sindhu\Downloads\gpay_statement_20260201_20260228.pdf")


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _setup_user(client, username: str = "test_user_linkage") -> str:
    client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    r_login = client.post(
        "/api/auth/login",
        json={"username": username, "password": "password123"},
    )
    return r_login.get_json()["token"]


# ---------------------------------------------------------------------------
# Test 1: Real Feb 2026 Google Pay PDF Parse & Reconciliation
# ---------------------------------------------------------------------------
def test_real_gpay_feb_2026_reconciliation():
    if not REAL_GPAY_FEB_PATH.exists():
        pytest.skip("Reference PDF not found at Downloads path")

    with open(REAL_GPAY_FEB_PATH, "rb") as f:
        pdf_bytes = f.read()

    result = parse_pdf(io.BytesIO(pdf_bytes))
    assert result.provider == "google_pay"
    assert len(result.transactions) == 68

    debits = [t for t in result.transactions if t.direction.lower() == "debit"]
    credits = [t for t in result.transactions if t.direction.lower() == "credit"]

    assert len(debits) == 54
    assert len(credits) == 14

    debit_sum = sum(t.amount for t in debits)
    credit_sum = sum(t.amount for t in credits)

    # Exact reconciliation to statement header (Sent: INR 3,790.25, Received: INR 3,592.00)
    assert debit_sum == pytest.approx(3790.25, abs=0.01)
    assert credit_sum == pytest.approx(3592.00, abs=0.01)


# ---------------------------------------------------------------------------
# Test 2: Duplicate Statement Re-upload & Seamless Linkage Resolution
# ---------------------------------------------------------------------------
def test_duplicate_reupload_and_import_resolution(client):
    token = _setup_user(client, "user_dup_resolution")

    if not REAL_GPAY_FEB_PATH.exists():
        pytest.skip("Reference PDF not found at Downloads path")

    with open(REAL_GPAY_FEB_PATH, "rb") as f:
        pdf_bytes = f.read()

    # First upload: 68 transactions inserted
    data1 = {"file": (io.BytesIO(pdf_bytes), REAL_GPAY_FEB_PATH.name)}
    r1 = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data=data1,
        content_type="multipart/form-data",
    )
    assert r1.status_code == 200
    res1 = r1.get_json()
    import_id_1 = res1["import_id"]
    assert res1["imported_count"] == 68
    assert res1["duplicate_count"] == 0

    # Second upload: 0 inserted, 68 duplicates skipped
    data2 = {"file": (io.BytesIO(pdf_bytes), REAL_GPAY_FEB_PATH.name)}
    r2 = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data=data2,
        content_type="multipart/form-data",
    )
    assert r2.status_code == 200
    res2 = r2.get_json()
    import_id_2 = res2["import_id"]
    assert res2["imported_count"] == 0
    assert res2["duplicate_count"] == 68

    # Verify import list marks duplicate re-upload and points to original
    r_list = client.get("/api/transactions/imports", headers=_auth_headers(token))
    assert r_list.status_code == 200
    imports = r_list.get_json()["imports"]
    assert len(imports) == 2

    imp2 = next(i for i in imports if i["id"] == import_id_2)
    assert imp2["is_duplicate_reupload"] is True
    assert imp2["original_import_id"] == import_id_1
    assert imp2["first_txn_date"] is not None
    assert imp2["last_txn_date"] is not None

    # Querying transactions using import_id_2 seamlessly resolves to import_id_1
    r_txns2 = client.get(
        f"/api/transactions/?import_id={import_id_2}",
        headers=_auth_headers(token),
    )
    assert r_txns2.status_code == 200
    txns2 = r_txns2.get_json()["transactions"]
    assert len(txns2) == 68

    # Querying summary using import_id_2 seamlessly resolves and returns exact totals
    r_sum2 = client.get(
        f"/api/transactions/summary?import_id={import_id_2}",
        headers=_auth_headers(token),
    )
    assert r_sum2.status_code == 200
    sum2 = r_sum2.get_json()
    assert sum2["total_debit"] == pytest.approx(3790.25, abs=0.01)
    assert sum2["total_credit"] == pytest.approx(3592.00, abs=0.01)
    assert sum2["active_import_id"] == import_id_1
    assert sum2["is_duplicate_reupload"] is True


# ---------------------------------------------------------------------------
# Test 3: Single-Month Statement Honest ML Unavailable Status
# ---------------------------------------------------------------------------
def test_single_month_statement_honest_ml_unavailable(client):
    token = _setup_user(client, "user_honest_ml")

    if not REAL_GPAY_FEB_PATH.exists():
        pytest.skip("Reference PDF not found at Downloads path")

    with open(REAL_GPAY_FEB_PATH, "rb") as f:
        pdf_bytes = f.read()

    r = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(pdf_bytes), REAL_GPAY_FEB_PATH.name)},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    import_id = r.get_json()["import_id"]

    # Request prediction on single-month statement
    pred_r = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"income": 40000.0, "budget": 10000.0, "import_id": import_id},
    )
    assert pred_r.status_code == 200
    pred = pred_r.get_json()

    assert pred["distinct_months_available"] == 1
    assert pred["is_provisional"] is True
    assert pred["ml_available"] is False
    assert pred["status"] == "provisional_baseline"
    assert "ML Unavailable" in pred["forecasting_method"]
    # Total debits must equal full statement debit sum (INR 3,790.25)
    assert pred["baseline_latest_total_debit"] == pytest.approx(3790.25, abs=0.01)
    # Core consumption excludes personal transfers (INR 1,751.00 P2P excluded)
    assert pred["actual_consumption"] == pytest.approx(2039.25, abs=0.01)
    assert pred["predicted_expense"] == pytest.approx(2039.25, abs=0.01)
    # Warnings explain that 2+ months are required for ML
    assert any("2+ calendar months" in w for w in pred["warnings"])


# ---------------------------------------------------------------------------
# Test 4: Multi-Month Statement Genuine ML Prediction
# ---------------------------------------------------------------------------
def test_multi_month_genuine_ml_prediction(client):
    token = _setup_user(client, "user_multi_month_ml")

    # Upload two distinct months (e.g. June and July 2026)
    csv_multi = (
        "Date,Details,Amount,Type,Category\n"
        "2026-06-05,Groceries Supermarket,4500.00,Debit,Groceries\n"
        "2026-06-12,Restaurant Dinner,1200.00,Debit,Food\n"
        "2026-06-20,Petrol Pump,1500.00,Debit,Transport\n"
        "2026-07-03,Groceries Supermarket,4800.00,Debit,Groceries\n"
        "2026-07-15,Restaurant Dinner,1600.00,Debit,Food\n"
        "2026-07-22,Petrol Pump,1400.00,Debit,Transport\n"
    )
    r_csv = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_multi.encode("utf-8")), "expenses_multi.csv")},
        content_type="multipart/form-data",
    )
    assert r_csv.status_code == 200

    pred_r = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"income": 50000.0, "budget": 15000.0},
    )
    assert pred_r.status_code == 200
    pred = pred_r.get_json()

    assert pred["distinct_months_available"] == 2
    assert pred["is_provisional"] is False
    assert pred["ml_available"] is True
    assert pred["status"] == "ml_prediction"
    assert "RandomForestRegressor" in pred["forecasting_method"]
    assert pred["predicted_expense"] > 0
    assert "feature_vector" in pred
    assert len(pred["feature_schema"]) == 11


# ---------------------------------------------------------------------------
# Test 5: Statement Period Synchronization (Prevents 2026-09 override)
# ---------------------------------------------------------------------------
def test_statement_period_synchronization_preserves_metrics(client):
    token = _setup_user(client, "user_period_sync")

    if not REAL_GPAY_FEB_PATH.exists():
        pytest.skip("Reference PDF not found at Downloads path")

    with open(REAL_GPAY_FEB_PATH, "rb") as f:
        pdf_bytes = f.read()

    r = client.post(
        "/api/transactions/import/pdf",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(pdf_bytes), REAL_GPAY_FEB_PATH.name)},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    import_id = r.get_json()["import_id"]

    # Request summary for Feb statement without month (defaults to statement scope)
    r_stmt = client.get(
        f"/api/transactions/summary?import_id={import_id}",
        headers=_auth_headers(token),
    )
    assert r_stmt.status_code == 200
    s_stmt = r_stmt.get_json()
    assert s_stmt["total_debit"] == pytest.approx(3790.25, abs=0.01)
    assert s_stmt["total_credit"] == pytest.approx(3592.00, abs=0.01)
    assert s_stmt["scoped_months"] == ["2026-02"]

    # When querying with month="2026-02", exact match returns same metrics
    r_feb = client.get(
        f"/api/transactions/summary?import_id={import_id}&month=2026-02",
        headers=_auth_headers(token),
    )
    assert r_feb.status_code == 200
    s_feb = r_feb.get_json()
    assert s_feb["total_debit"] == pytest.approx(3790.25, abs=0.01)
    assert s_feb["total_credit"] == pytest.approx(3592.00, abs=0.01)
    assert s_feb["scoped_months"] == ["2026-02"]


# ---------------------------------------------------------------------------
# Test 6: Production SQLite Database Safety Verification
# ---------------------------------------------------------------------------
def test_production_database_safety():
    import sqlite3

    prod_db = Path(__file__).resolve().parent.parent / "data" / "finance.db"
    assert prod_db.exists()

    conn = sqlite3.connect(prod_db)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM transactions")
    txn_count = cur.fetchone()[0]

    # Must preserve exactly 1,124 genuine user transactions for users 1 and 8, and at least 1,124 overall
    cur.execute("SELECT COUNT(*) FROM transactions WHERE user_id IN (1, 8)")
    orig_txns = cur.fetchone()[0]
    conn.close()

    assert orig_txns == 1124, f"Expected 1,124 original production transactions, found {orig_txns}"
    assert txn_count >= 1124, f"Expected at least 1,124 total production transactions, found {txn_count}"


# ---------------------------------------------------------------------------
# Test 7: Real Sept 2026 GPay PDF Parse & Upload #61 Duplicate Resolution
# ---------------------------------------------------------------------------
REAL_GPAY_SEPT_PATH = Path(r"C:\Users\p.gagana sindhu\Downloads\gpay_statement_20260901_20260930.pdf")

def test_real_gpay_sept_2026_reconciliation_and_upload_61():
    import sqlite3

    if REAL_GPAY_SEPT_PATH.exists():
        with open(REAL_GPAY_SEPT_PATH, "rb") as f:
            pdf_bytes = f.read()
        res = parse_pdf(io.BytesIO(pdf_bytes))
        assert res.provider == "google_pay"
        assert len(res.transactions) == 34
        debits = [t for t in res.transactions if t.direction.lower() == "debit"]
        credits = [t for t in res.transactions if t.direction.lower() == "credit"]
        assert len(debits) == 27
        assert len(credits) == 7
        assert sum(t.amount for t in debits) == pytest.approx(13331.32, abs=0.01)
        assert sum(t.amount for t in credits) == pytest.approx(20236.00, abs=0.01)

    # Verify Upload #61 resolution in production database
    prod_db = Path(__file__).resolve().parent.parent / "data" / "finance.db"
    if prod_db.exists():
        conn = sqlite3.connect(prod_db)
        conn.row_factory = sqlite3.Row
        txns_61 = get_user_transactions(conn, 1, source_import_id=61)
        assert len(txns_61) == 34
        sum_61 = dashboard_summary(conn, 1, period="all", source_import_id=61)
        conn.close()

        assert sum_61["total_debit"] == pytest.approx(13331.32, abs=0.01)
        assert sum_61["total_credit"] == pytest.approx(20236.00, abs=0.01)
        assert sum_61["consumption_debit"] == pytest.approx(1626.32, abs=0.01)
        assert sum_61["personal_transfers"] == pytest.approx(11705.00, abs=0.01)


# ---------------------------------------------------------------------------
# Test 8: Real PhonePe Jan–Feb 2026 PDF Parse & Upload #62 Reconciliation
# ---------------------------------------------------------------------------
REAL_PHONEPE_PATH = Path(r"C:\Users\p.gagana sindhu\Downloads\PhonePe_Statement_Jan2026_Feb2026 (1).pdf")

def test_real_phonepe_jan_feb_2026_reconciliation_and_upload_62():
    import sqlite3

    if REAL_PHONEPE_PATH.exists():
        with open(REAL_PHONEPE_PATH, "rb") as f:
            pdf_bytes = f.read()
        res = parse_pdf(io.BytesIO(pdf_bytes))
        assert res.provider == "phonepe"
        assert len(res.transactions) == 147
        debits = [t for t in res.transactions if t.direction.lower() == "debit"]
        credits = [t for t in res.transactions if t.direction.lower() == "credit"]
        assert len(debits) == 114
        assert len(credits) == 33
        assert sum(t.amount for t in debits) == pytest.approx(62102.16, abs=0.01)
        assert sum(t.amount for t in credits) == pytest.approx(4580.00, abs=0.01)

    # Verify Upload #62 in production database (full vs February subset)
    prod_db = Path(__file__).resolve().parent.parent / "data" / "finance.db"
    if prod_db.exists():
        conn = sqlite3.connect(prod_db)
        conn.row_factory = sqlite3.Row

        # Full Mode A statement
        s_full = dashboard_summary(conn, 1, period="all", source_import_id=62)
        assert s_full["total_debit"] == pytest.approx(62102.16, abs=0.01)
        assert s_full["total_credit"] == pytest.approx(4580.00, abs=0.01)
        assert s_full["consumption_debit"] == pytest.approx(6584.00, abs=0.01)
        assert s_full["scoped_months"] == ["2026-01", "2026-02"]

        # February-only narrowing
        s_feb = dashboard_summary(conn, 1, selected_month="2026-02", source_import_id=62)
        conn.close()

        assert s_feb["total_debit"] == pytest.approx(46564.16, abs=0.01)
        assert s_feb["total_credit"] == pytest.approx(3875.00, abs=0.01)
        assert s_feb["consumption_debit"] == pytest.approx(5619.00, abs=0.01)
        assert s_feb["scoped_months"] == ["2026-02"]


# ---------------------------------------------------------------------------
# Test 9: Trained ML Model Performance vs Naive Baseline
# ---------------------------------------------------------------------------
def test_trained_expense_model_performance():
    import joblib
    from sklearn.metrics import mean_absolute_error
    from scripts.train_expense_model import build_training_matrix

    model_path = Path(__file__).resolve().parent.parent / "models" / "expense_model_v2.pkl"
    assert model_path.exists()

    model = joblib.load(model_path)
    features = list(model.feature_names_in_)
    assert len(features) == 11

    matrix = build_training_matrix()
    assert len(matrix) >= 2

    X = matrix[features]
    y = matrix["target_next_consumption"]
    baseline = matrix["prev_expense"]

    preds = model.predict(X)
    mae_model = mean_absolute_error(y, preds)
    mae_baseline = mean_absolute_error(y, baseline)

    assert mae_model < mae_baseline
    pct_imp = (mae_baseline - mae_model) / mae_baseline * 100.0
    assert pct_imp >= 50.0


# ---------------------------------------------------------------------------
# Test 10: Calendar Month Forecast Targets & Exact Month Transitions
# ---------------------------------------------------------------------------
def test_calendar_month_forecast_targets_and_isolation():
    import sqlite3
    prod_db = Path(__file__).resolve().parent.parent / "data" / "finance.db"
    assert prod_db.exists()

    conn = sqlite3.connect(prod_db)
    conn.row_factory = sqlite3.Row

    # 1. GPay September 2026 -> Forecast target October 2026 (Single-month baseline, ML unavailable)
    df_sept = get_user_transactions(conn, 1, source_import_id=63)
    p_sept = predict_next_month_expense(df_sept, 40000.0, 10000.0, target_month="2026-09", provider="google_pay")
    assert p_sept["reference_month"] == "2026-09"
    assert p_sept["predicted_for_month"] == "2026-10"
    assert p_sept["predicted_expense"] == pytest.approx(1626.32, abs=0.01)
    assert p_sept["is_provisional"] is True
    assert p_sept["ml_available"] is False

    # 2. PhonePe January 2026 -> Forecast target February 2026 (Earliest month baseline, ML unavailable)
    df_phonepe = get_user_transactions(conn, 1, source_import_id=62)
    p_jan = predict_next_month_expense(df_phonepe, 40000.0, 10000.0, target_month="2026-01", provider="phonepe")
    assert p_jan["reference_month"] == "2026-01"
    assert p_jan["predicted_for_month"] == "2026-02"
    assert p_jan["predicted_expense"] == pytest.approx(965.00, abs=0.01)
    assert p_jan["is_provisional"] is True
    assert p_jan["ml_available"] is False

    # 3. PhonePe February 2026 -> Forecast target March 2026 (Genuine ML Prediction with Jan as prev_expense)
    p_feb = predict_next_month_expense(df_phonepe, 40000.0, 10000.0, target_month="2026-02", provider="phonepe")
    assert p_feb["reference_month"] == "2026-02"
    assert p_feb["predicted_for_month"] == "2026-03"
    assert p_feb["predicted_expense"] > 0
    assert p_feb["is_provisional"] is False
    assert p_feb["ml_available"] is True
    assert "RandomForestRegressor" in p_feb["forecasting_method"]
    assert p_feb["prior_month"] == "2026-01"
    assert "2026-02" in p_feb["feature_source_summary"]
    assert "2026-01" in p_feb["feature_source_summary"]
    assert p_feb["feature_vector"]["prev_expense"] == pytest.approx(965.00, abs=0.01)

    # 4. PhonePe Full Statement Period -> Forecast target March 2026 (Genuine ML Prediction)
    p_full = predict_next_month_expense(df_phonepe, 40000.0, 10000.0, target_month=None, provider="phonepe")
    assert p_full["reference_month"] == "2026-02"
    assert p_full["predicted_for_month"] == "2026-03"
    assert p_full["is_provisional"] is False
    assert p_full["ml_available"] is True

    conn.close()


# ---------------------------------------------------------------------------
# Test 11: Duplicate Upload with Different Filename Preserves Date Bounds
# ---------------------------------------------------------------------------
def test_duplicate_upload_preserves_date_bounds_not_whole_db():
    import sqlite3
    prod_db = Path(__file__).resolve().parent.parent / "data" / "finance.db"
    assert prod_db.exists()

    conn = sqlite3.connect(prod_db)
    conn.row_factory = sqlite3.Row

    # Querying duplicate Upload #63 (September 2026) must return strictly 34 records,
    # NOT the 322 records of original 6-month Upload #2
    txns_63 = get_user_transactions(conn, 1, source_import_id=63)
    assert len(txns_63) == 34

    # Full period summary must be strictly ₹13,331.32 debits, NOT ₹204,171.57
    s_63 = dashboard_summary(conn, 1, period="all", source_import_id=63)
    assert s_63["total_debit"] == pytest.approx(13331.32, abs=0.01)
    assert s_63["total_credit"] == pytest.approx(20236.00, abs=0.01)
    assert s_63["total_debit"] < 20000.0  # Proves whole-DB totals (204k) are never returned

    conn.close()


# ---------------------------------------------------------------------------
# Test 12: Incoming Transaction with Digits in Sender Name (e.g. Karthik07)
# ---------------------------------------------------------------------------
def test_incoming_transaction_with_digits_in_sender_name():
    from parsers.google_pay import GooglePayParser

    text = """
    Transaction statement
    01 September 2026 - 30 September 2026
    Sent
    ₹50
    Received
    ₹30
    18 Sep, 2026
    08:30 AM
    Received from Karthik07 Metikal
    UPI Transaction ID: 626144299574
    Paid to State Bank of India 1794
    ₹30
    """
    parser = GooglePayParser()
    res = parser.parse(text)
    assert len(res.transactions) == 1
    txn = res.transactions[0]

    assert txn.direction == "credit"
    assert "Karthik" in txn.merchant
    assert txn.amount == 30.0
    assert txn.upi_reference == "626144299574"


# ---------------------------------------------------------------------------
# Test 13: Model Training Metadata & Out-of-Sample Validation Integrity
# ---------------------------------------------------------------------------
def test_walk_forward_validation_metadata_integrity():
    import json
    meta_path = Path(__file__).resolve().parent.parent / "models" / "expense_model_v2_metadata.json"
    assert meta_path.exists()

    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)

    assert meta["model_name"] == "RandomForestRegressor"
    assert meta["feature_count"] == 11
    assert meta["training_samples"] >= 7
    assert meta["in_sample_improvement_pct"] >= 50.0
    assert meta["walk_forward_out_of_sample_mae"] > 0
    assert meta["walk_forward_baseline_mae"] > 0


# ---------------------------------------------------------------------------
# Test 14: Strict Consecutive Temporal Gap Handling & ML Divergence Transparency
# ---------------------------------------------------------------------------
def test_strict_consecutive_temporal_gap_and_divergence_transparency():
    import sqlite3
    from scripts.train_expense_model import build_training_matrix

    prod_db = Path(__file__).resolve().parent.parent / "data" / "finance.db"
    assert prod_db.exists()

    # 1. Verify strict_consecutive catches the missing March 2026 gap
    matrix_strict = build_training_matrix(prod_db, strict_consecutive=True)
    assert len(matrix_strict) == 7
    # Verify no row in strict matrix pairs Feb 2026 with April 2026
    for _, r in matrix_strict.iterrows():
        # Cur month 2026-02 must NOT have target 2026-04
        if r["month"] == "2026-02":
            pytest.fail("2026-02 cannot be in strict consecutive matrix because next month 2026-03 is missing")
        if r["month"] == "2026-04":
            pytest.fail("2026-04 cannot be in strict consecutive matrix because prior month 2026-03 is missing")

    # 2. Verify divergence tracking for PhonePe Feb
    conn = sqlite3.connect(prod_db)
    conn.row_factory = sqlite3.Row
    df_phonepe = get_user_transactions(conn, 1, source_import_id=62)
    p_feb = predict_next_month_expense(df_phonepe, 40000.0, 10000.0, target_month="2026-02", provider="phonepe")

    assert p_feb["is_divergent"] is True
    assert p_feb["divergence_pct"] > 100.0
    conn.close()



