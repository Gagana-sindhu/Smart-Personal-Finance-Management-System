"""CSV statement parser with flexible column alias resolution, multi-format validation, and preview."""

from __future__ import annotations

import io
import re
from typing import Any

import pandas as pd

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "date": (
        "date",
        "txn_date",
        "txn date",
        "transaction date",
        "transaction_date",
        "payment date",
        "booking date",
        "value date",
        "posting date",
        "trans date",
    ),
    "details": (
        "details",
        "description",
        "merchant",
        "narration",
        "particulars",
        "payee",
        "beneficiary",
        "remarks",
        "transaction details",
        "merchant name",
        "party name",
        "account/merchant",
        "name",
    ),
    "type": (
        "type",
        "direction",
        "dr/cr",
        "dr_cr",
        "transaction type",
        "txn type",
        "cr/dr",
        "d/c",
        "credit/debit",
        "debit/credit",
        "entry type",
        "action",
    ),
    "amount": (
        "amount",
        "value",
        "transaction amount",
        "txn amount",
        "amt",
        "sum",
        "net amount",
    ),
    "debit_col": (
        "debit",
        "debit amount",
        "dr amount",
        "withdrawal",
        "withdrawal amount",
        "withdrawals",
        "debit (inr)",
        "debit(inr)",
        "paid out",
    ),
    "credit_col": (
        "credit",
        "credit amount",
        "cr amount",
        "deposit",
        "deposit amount",
        "deposits",
        "credit (inr)",
        "credit(inr)",
        "paid in",
    ),
    "category": (
        "category",
        "expense category",
        "tag",
        "tags",
        "classification",
        "expense type",
    ),
    "reference": (
        "reference",
        "upi",
        "upi_reference",
        "upi ref",
        "transaction id",
        "txn id",
        "ref",
        "ref no",
        "ref number",
        "reference number",
        "utr",
        "rrn",
        "order id",
    ),
    "status": (
        "status",
        "txn status",
        "payment status",
        "transaction status",
        "state",
    ),
}

REQUIRED_CANONICAL_COLUMNS = {"date", "details"}


class CsvParseError(ValueError):
    """Raised when CSV structure, encoding, or contents fail validation."""
    pass


def clean_amount(val: Any) -> float:
    """Parse numeric amount from currency string, formatted number, or int/float."""
    if pd.isna(val):
        raise CsvParseError("Encountered empty amount value.")
    if isinstance(val, (int, float)):
        amt = float(abs(val))
        return amt

    s = str(val).strip()
    for token in ("₹", "$", "€", "£", "INR", "Rs.", "Rs", "rs.", "rs"):
        s = s.replace(token, "")
    s = s.replace(",", "").strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    try:
        amt = float(s)
        return float(abs(amt))
    except ValueError:
        raise CsvParseError(f"Invalid numeric amount '{val}'.")


def clean_direction(val: Any) -> str:
    """Normalize direction to either 'debit' or 'credit'."""
    if pd.isna(val):
        return "debit"
    s = str(val).strip().lower()
    if s in {
        "dr", "debit", "out", "expense", "paid", "withdrawal", "sent",
        "d", "transfer to", "payment", "debited", "to"
    }:
        return "debit"
    if s in {
        "cr", "credit", "in", "income", "received", "deposit",
        "c", "transfer from", "refund", "credited", "from", "cashback"
    }:
        return "credit"
    return "debit"


def clean_date(val: Any) -> str:
    """Parse date from common Indian & international banking formats."""
    if pd.isna(val):
        raise CsvParseError("Encountered empty date value.")
    s = str(val).strip()
    if not s:
        raise CsvParseError("Encountered empty date value.")
    dt = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=True)
    if pd.isna(dt):
        for fmt in (
            "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%m/%d/%Y",
            "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d-%B-%Y",
            "%Y/%m/%d", "%d/%m/%y", "%d-%m-%y",
        ):
            try:
                dt = pd.to_datetime(s, format=fmt)
                break
            except Exception:
                pass
    if pd.isna(dt):
        raise CsvParseError(f"Invalid date format '{val}'.")
    return dt.date().isoformat()


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Map flexible user-provided column names to canonical schema."""
    mapping: dict[str, str] = {}
    lower_cols = {str(c).strip().lower(): c for c in df.columns}

    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lower_cols:
                mapping[lower_cols[alias]] = canonical
                break

    out = df.rename(columns=mapping)

    # Check if split debit/credit columns exist when amount/type are missing
    has_amount = "amount" in out.columns
    has_type = "type" in out.columns
    has_debit = "debit_col" in out.columns
    has_credit = "credit_col" in out.columns

    if not has_amount and (has_debit or has_credit):
        synth_amounts: list[float] = []
        synth_types: list[str] = []
        for _, row in out.iterrows():
            d_val = row.get("debit_col")
            c_val = row.get("credit_col")
            d_amt = 0.0
            c_amt = 0.0
            if pd.notna(d_val):
                try:
                    d_amt = clean_amount(d_val)
                except Exception:
                    d_amt = 0.0
            if pd.notna(c_val):
                try:
                    c_amt = clean_amount(c_val)
                except Exception:
                    c_amt = 0.0

            if c_amt > 0 and d_amt == 0:
                synth_amounts.append(c_amt)
                synth_types.append("credit")
            elif d_amt > 0:
                synth_amounts.append(d_amt)
                synth_types.append("debit")
            else:
                synth_amounts.append(0.0)
                synth_types.append("debit")
        out["amount"] = synth_amounts
        out["type"] = synth_types
    elif has_amount and not has_type:
        synth_types = []
        synth_amounts = []
        for val in out["amount"]:
            if pd.isna(val):
                synth_amounts.append(0.0)
                synth_types.append("debit")
            elif isinstance(val, (int, float)) and val < 0:
                synth_amounts.append(abs(float(val)))
                synth_types.append("debit")
            else:
                try:
                    amt = clean_amount(val)
                    synth_amounts.append(amt)
                    synth_types.append("debit")
                except Exception:
                    synth_amounts.append(0.0)
                    synth_types.append("debit")
        out["amount"] = synth_amounts
        out["type"] = synth_types

    missing = {"date", "details", "amount", "type"} - set(out.columns)
    if missing:
        missing_fmt = ", ".join(f"'{m}'" for m in sorted(missing))
        aliases_hint = []
        for m in sorted(missing):
            if m in COLUMN_ALIASES:
                aliases_hint.append(f"{m} (accepted: {', '.join(COLUMN_ALIASES[m][:4])})")
        raise CsvParseError(
            f"CSV file is missing required columns: {missing_fmt}.\n"
            f"Please ensure your CSV includes columns matching:\n- "
            + "\n- ".join(aliases_hint)
        )
    return out


def read_csv_bytes(data: bytes) -> pd.DataFrame:
    """Decode raw bytes into a DataFrame supporting UTF-8, UTF-8 with BOM, and Latin-1."""
    if not data or not data.strip():
        raise CsvParseError("Uploaded CSV file is empty. Please provide a valid CSV file.")

    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            df = pd.read_csv(io.BytesIO(data), encoding=encoding)
            if df.empty:
                raise CsvParseError("Uploaded CSV file contains no data rows.")
            return df
        except UnicodeDecodeError:
            continue
        except Exception as exc:
            if isinstance(exc, CsvParseError):
                raise
            raise CsvParseError(f"Error reading CSV content: {exc}")

    raise CsvParseError("Could not decode CSV file. Please save as UTF-8 format.")


def preview_csv(data: bytes, filename: str | None = None) -> dict[str, Any]:
    """Inspect and preview a CSV statement without persisting to database."""
    from backend.services.ml_service import classify_merchant
    from config.merchant_rules import normalize_merchant_name

    df_raw = read_csv_bytes(data)
    df = normalize_columns(df_raw)

    valid_txns: list[dict[str, Any]] = []
    invalid_reasons: list[str] = []

    for idx, row in df.iterrows():
        row_num = idx + 1
        try:
            date_iso = clean_date(row["date"])
            amt = clean_amount(row["amount"])
            if amt <= 0:
                invalid_reasons.append(f"Row {row_num}: Amount must be positive (got {amt})")
                continue
            direction = clean_direction(row["type"])
            raw_details = str(row.get("details", "")).strip() or "Unknown"
            merchant = normalize_merchant_name(raw_details) or "Unknown"
            cat_hint = str(row.get("category", "")).strip() if "category" in row and pd.notna(row.get("category")) else ""
            if not cat_hint or cat_hint.lower() in {"others", "uncategorized", "nan", "none"}:
                cat, _ = classify_merchant(merchant, direction=direction)
                category = cat or "Others"
            else:
                category = cat_hint

            upi = str(row.get("reference", "")).strip() if "reference" in row and pd.notna(row.get("reference")) else ""
            status = str(row.get("status", "")).strip().lower() if "status" in row and pd.notna(row.get("status")) else "completed"

            valid_txns.append(
                {
                    "txn_date": date_iso,
                    "txn_time": None,
                    "merchant": merchant,
                    "amount": amt,
                    "direction": direction,
                    "category": category,
                    "upi_reference": upi or None,
                    "status": status or "completed",
                    "source_provider": "csv",
                }
            )
        except Exception as exc:
            invalid_reasons.append(f"Row {row_num}: {exc}")

    dates = [t["txn_date"] for t in valid_txns]
    min_date = min(dates) if dates else None
    max_date = max(dates) if dates else None
    months = sorted({d[:7] for d in dates})

    warnings = []
    if invalid_reasons:
        warnings.append(f"{len(invalid_reasons)} row(s) had invalid data and were excluded.")

    return {
        "provider": "csv",
        "detected_provider": "csv",
        "filename": filename or "statement.csv",
        "rows_read": len(df_raw),
        "total_extracted": len(valid_txns),
        "transaction_count": len(valid_txns),
        "valid_count": len(valid_txns),
        "invalid_count": len(invalid_reasons),
        "invalid_reasons": invalid_reasons,
        "date_range": {"start": min_date, "end": max_date},
        "months": months,
        "month_count": len(months),
        "transactions": valid_txns,
        "sample_transactions": valid_txns[:10],
        "warnings": warnings,
    }
