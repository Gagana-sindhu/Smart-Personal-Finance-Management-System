from __future__ import annotations

import io
from datetime import date


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_login_and_isolation(client):
    r = client.post("/api/auth/register", json={"username": "alice", "password": "secret1"})
    assert r.status_code == 201

    r = client.post("/api/auth/login", json={"username": "alice", "password": "secret1"})
    assert r.status_code == 200
    token_a = r.get_json()["token"]

    r = client.post("/api/auth/register", json={"username": "bob", "password": "secret2"})
    assert r.status_code == 201
    r = client.post("/api/auth/login", json={"username": "bob", "password": "secret2"})
    token_b = r.get_json()["token"]

    r = client.post(
        "/api/transactions/manual",
        headers=_auth_headers(token_a),
        json={
            "txn_date": date.today().isoformat(),
            "amount": 100,
            "merchant": "Alice only",
            "category": "Food",
            "direction": "debit",
        },
    )
    assert r.status_code == 201

    r = client.get("/api/transactions/", headers=_auth_headers(token_a))
    assert len(r.get_json()["transactions"]) == 1

    r = client.get("/api/transactions/", headers=_auth_headers(token_b))
    assert r.get_json()["transactions"] == []


def test_predict_requires_history(client):
    client.post("/api/auth/register", json={"username": "user1", "password": "secret1"})
    r = client.post("/api/auth/login", json={"username": "user1", "password": "secret1"})
    token = r.get_json()["token"]

    r = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"income": 50000, "budget": 20000},
    )
    assert r.status_code == 422


def test_csv_import(client):
    client.post("/api/auth/register", json={"username": "csvuser", "password": "secret1"})
    r = client.post("/api/auth/login", json={"username": "csvuser", "password": "secret1"})
    token = r.get_json()["token"]

    csv_body = (
        "Date,Details,Type,Amount,Category\n"
        "2025-10-01,Paid to Swiggy,DEBIT,221.0,Food\n"
        "2025-11-01,Paid to Zomato,DEBIT,150.0,Food\n"
    ).encode("utf-8")

    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_body), "sample.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    assert r.get_json()["imported"] == 2

    r = client.get("/api/transactions/summary", headers=_auth_headers(token))
    summary = r.get_json()
    assert summary["total_debit"] == 371.0
    assert summary["available_months"] == ["2025-10", "2025-11"]
    assert summary["month_count"] == 2

    r = client.get(
        "/api/transactions/summary",
        headers=_auth_headers(token),
        query_string={"month": "2025-10"},
    )
    oct_summary = r.get_json()
    assert oct_summary["consumption_debit"] == 221.0
    assert oct_summary["period_label"] == "2025-10"

    r2 = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_body), "sample.csv")},
        content_type="multipart/form-data",
    )
    assert r2.status_code == 200
    assert r2.get_json()["duplicate"] == 2
    assert r2.get_json()["imported"] == 0

    r = client.post(
        "/api/predict/",
        headers=_auth_headers(token),
        json={"income": 50000, "budget": 20000},
    )
    assert r.status_code == 200
    pred = r.get_json()
    assert pred["predicted_for_month"] == "2025-12"
    assert pred["reference_month"] == "2025-11"
    assert "Food" in pred["feature_schema"]
    assert "Month_num" in pred["feature_schema"]


def test_six_month_csv_and_delete_updates_summary(client):
    client.post("/api/auth/register", json={"username": "sixuser", "password": "secret1"})
    r = client.post("/api/auth/login", json={"username": "sixuser", "password": "secret1"})
    token = r.get_json()["token"]

    lines = ["Date,Details,Type,Amount,Category"]
    for i, month in enumerate(["01", "02", "03", "04", "05", "06"], start=1):
        lines.append(f"2025-{month}-15,Paid to Swiggy,DEBIT,{i * 10}.0,Food")
    csv_body = ("\n".join(lines) + "\n").encode("utf-8")

    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(csv_body), "six.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    assert r.get_json()["imported"] == 6

    r = client.get("/api/transactions/summary", headers=_auth_headers(token))
    summary = r.get_json()
    assert summary["month_count"] == 6
    assert summary["available_months"] == [
        "2025-01",
        "2025-02",
        "2025-03",
        "2025-04",
        "2025-05",
        "2025-06",
    ]
    assert summary["consumption_debit"] == 210.0
    assert [b["consumption_debit"] for b in summary["monthly_breakdown"]] == [
        10,
        20,
        30,
        40,
        50,
        60,
    ]

    txns = client.get("/api/transactions/", headers=_auth_headers(token)).get_json()[
        "transactions"
    ]
    txn_id = txns[0]["id"]
    r = client.delete(f"/api/transactions/{txn_id}", headers=_auth_headers(token))
    assert r.status_code == 200
    after = client.get("/api/transactions/summary", headers=_auth_headers(token)).get_json()
    assert after["consumption_debit"] == 210.0 - float(txns[0]["amount"])


def test_invalid_csv_rejected(client):
    client.post("/api/auth/register", json={"username": "badcsv", "password": "secret1"})
    r = client.post("/api/auth/login", json={"username": "badcsv", "password": "secret1"})
    token = r.get_json()["token"]
    r = client.post(
        "/api/transactions/import/csv",
        headers=_auth_headers(token),
        data={"file": (io.BytesIO(b"foo,bar\n1,2\n"), "bad.csv")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 422
