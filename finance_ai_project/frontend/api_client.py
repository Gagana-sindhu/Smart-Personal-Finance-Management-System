"""HTTP client for the Flask backend."""

from __future__ import annotations

import os
from typing import Any

import requests

API_BASE = os.getenv("API_BASE_URL", "http://127.0.0.1:5000")


class ApiError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _headers(token: str | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def register(username: str, password: str) -> dict[str, Any]:
    r = requests.post(
        f"{API_BASE}/api/auth/register",
        json={"username": username, "password": password},
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def login(username: str, password: str) -> dict[str, Any]:
    r = requests.post(
        f"{API_BASE}/api/auth/login",
        json={"username": username, "password": password},
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def get_me(token: str) -> dict[str, Any]:
    r = requests.get(
        f"{API_BASE}/api/auth/me",
        headers=_headers(token),
        timeout=15,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def logout(token: str) -> None:
    requests.post(f"{API_BASE}/api/auth/logout", headers=_headers(token), timeout=15)


def get_summary(
    token: str,
    month: str | None = None,
    period: str | None = None,
    provider: str | None = None,
    import_id: int | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if month:
        params["month"] = month
    if period:
        params["period"] = period
    if provider and provider.lower() not in {"all", "all providers", "none", ""}:
        params["provider"] = provider
    if import_id is not None:
        params["import_id"] = import_id
    r = requests.get(
        f"{API_BASE}/api/transactions/summary",
        headers=_headers(token),
        params=params,
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def list_imports(token: str) -> list[dict[str, Any]]:
    r = requests.get(
        f"{API_BASE}/api/transactions/imports",
        headers=_headers(token),
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json().get("imports", [])


def recategorize_transactions(token: str) -> dict[str, Any]:
    r = requests.post(
        f"{API_BASE}/api/transactions/recategorize",
        headers=_headers(token),
        timeout=60,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def list_transactions(token: str, **params: Any) -> list[dict[str, Any]]:
    r = requests.get(
        f"{API_BASE}/api/transactions/",
        headers=_headers(token),
        params=params,
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json().get("transactions", [])


def get_budget(token: str) -> dict[str, Any]:
    r = requests.get(
        f"{API_BASE}/api/transactions/budget",
        headers=_headers(token),
        timeout=15,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def set_budget(
    token: str,
    monthly_income: float,
    monthly_budget: float,
    category_budgets: dict[str, float] | None = None,
) -> None:
    payload: dict[str, Any] = {
        "monthly_income": monthly_income,
        "monthly_budget": monthly_budget,
    }
    if category_budgets is not None:
        payload["category_budgets"] = category_budgets
    r = requests.post(
        f"{API_BASE}/api/transactions/budget",
        headers=_headers(token),
        json=payload,
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)


def preview_pdf(
    token: str,
    file_bytes: bytes,
    filename: str,
    provider: str | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if provider and provider.lower() not in {"auto", "all", "none", ""}:
        data["provider"] = provider
    r = requests.post(
        f"{API_BASE}/api/transactions/import/pdf/preview",
        headers=_headers(token),
        files={"file": (filename, file_bytes, "application/pdf")},
        data=data,
        timeout=120,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def import_pdf(
    token: str,
    file_bytes: bytes,
    filename: str,
    provider: str | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if provider and provider.lower() not in {"auto", "all", "none", ""}:
        data["provider"] = provider
    r = requests.post(
        f"{API_BASE}/api/transactions/import/pdf",
        headers=_headers(token),
        files={"file": (filename, file_bytes, "application/pdf")},
        data=data,
        timeout=120,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def preview_csv(token: str, file_bytes: bytes, filename: str) -> dict[str, Any]:
    r = requests.post(
        f"{API_BASE}/api/transactions/import/csv/preview",
        headers=_headers(token),
        files={"file": (filename, file_bytes, "text/csv")},
        timeout=120,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def import_csv(token: str, file_bytes: bytes, filename: str) -> dict[str, Any]:
    r = requests.post(
        f"{API_BASE}/api/transactions/import/csv",
        headers=_headers(token),
        files={"file": (filename, file_bytes, "text/csv")},
        timeout=120,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def add_manual(
    token: str,
    txn_date: str,
    amount: float,
    category: str,
    merchant: str = "Manual expense",
    direction: str = "debit",
) -> None:
    r = requests.post(
        f"{API_BASE}/api/transactions/manual",
        headers=_headers(token),
        json={
            "txn_date": txn_date,
            "amount": amount,
            "category": category,
            "merchant": merchant,
            "direction": direction,
        },
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)


def delete_transaction(token: str, txn_id: int) -> None:
    r = requests.delete(
        f"{API_BASE}/api/transactions/{txn_id}",
        headers=_headers(token),
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)


def predict(
    token: str,
    income: float,
    budget: float,
    target_month: str | None = None,
    provider: str | None = None,
    import_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    transactions: list[dict[str, Any]] | None = None,
    statement_name: str | None = None,
    statement_scoped: bool = False,
) -> dict[str, Any]:
    body: dict[str, Any] = {"income": income, "budget": budget}
    if target_month:
        body["target_month"] = target_month
    if provider:
        body["provider"] = provider
    if import_id is not None:
        body["import_id"] = import_id
    if start_date:
        body["start_date"] = start_date
    if end_date:
        body["end_date"] = end_date
    if transactions:
        body["transactions"] = transactions
    if statement_name:
        body["statement_name"] = statement_name
    if statement_scoped:
        body["statement_scoped"] = True

    r = requests.post(
        f"{API_BASE}/api/predict/",
        headers=_headers(token),
        json=body,
        timeout=30,
    )
    if r.status_code >= 400:
        raise ApiError(r.json().get("error", r.text), r.status_code)
    return r.json()


def update_category(token: str, txn_id: int, merchant: str, category: str) -> None:
    requests.patch(
        f"{API_BASE}/api/transactions/{txn_id}",
        headers=_headers(token),
        json={"category": category, "merchant": merchant},
        timeout=30,
    )
    requests.post(
        f"{API_BASE}/api/transactions/category-correction",
        headers=_headers(token),
        json={"merchant": merchant, "category": category},
        timeout=30,
    )
