from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any

import pandas as pd

from backend.database import execute, fetch_all, fetch_one
from backend.services.csv_import import (
    clean_amount,
    clean_date,
    clean_direction,
    normalize_columns,
    read_csv_bytes,
)
from backend.services.finance_analytics import compute_period_metrics
from backend.services.ml_service import classify_merchant
from config.categories import UNCATEGORIZED
from config.merchant_rules import normalize_merchant_name
from parsers.normalize import ParsedTransaction, ParseResult


def compute_transaction_fingerprint(
    txn: ParsedTransaction,
    provider: str = "",
    occurrence: int = 0,
) -> str:
    prov = (provider or "unknown").lower().strip()
    if txn.upi_reference and txn.upi_reference.strip():
        return f"upi:{prov}:{txn.upi_reference.strip()}"

    merchant_clean = (txn.merchant or "").lower().strip()
    time_clean = (txn.txn_time or "").strip()
    raw = f"{prov}|{txn.txn_date}|{time_clean}|{txn.amount:.2f}|{merchant_clean}|{txn.direction}|{occurrence}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"fp:{prov}:{digest}"


def _fingerprint(txn: ParsedTransaction, provider: str = "", occurrence: int = 0) -> str:
    return compute_transaction_fingerprint(txn, provider=provider, occurrence=occurrence)


def get_user_transactions(
    conn: sqlite3.Connection,
    user_id: int,
    start_date: str | None = None,
    end_date: str | None = None,
    direction: str | None = None,
    category: str | None = None,
    search: str | None = None,
    source_provider: str | None = None,
    source_import_id: int | None = None,
) -> pd.DataFrame:
    effective_import_id = source_import_id
    eff_start_date = start_date
    eff_end_date = end_date

    if source_import_id is not None:
        effective_import_id = int(source_import_id)
        # Check if direct transactions exist
        cnt_row = fetch_one(
            conn,
            "SELECT COUNT(*) as cnt FROM transactions WHERE user_id = ? AND source_import_id = ?",
            (user_id, effective_import_id),
        )
        cnt_val = (cnt_row["cnt"] if (isinstance(cnt_row, sqlite3.Row) or isinstance(cnt_row, dict)) else cnt_row[0]) if cnt_row else 0
        if cnt_row and cnt_val == 0:
            ih_cols = [r[1] for r in conn.execute("PRAGMA table_info(import_history)").fetchall()]
            extra_cols = ""
            if "original_import_id" in ih_cols:
                extra_cols += ", original_import_id"
            if "statement_start_date" in ih_cols:
                extra_cols += ", statement_start_date"
            if "statement_end_date" in ih_cols:
                extra_cols += ", statement_end_date"

            ih_row = fetch_one(
                conn,
                f"SELECT id, filename, provider, duplicate_count{extra_cols} FROM import_history WHERE id = ? AND user_id = ?",
                (effective_import_id, user_id),
            )
            if ih_row:
                ih_d = dict(ih_row)
                if ih_d.get("duplicate_count", 0) > 0:
                    orig_id = ih_d.get("original_import_id")
                    s_date = ih_d.get("statement_start_date")
                    e_date = ih_d.get("statement_end_date")

                    fname = ih_d.get("filename") or ""
                    prov = (ih_d.get("provider") or "").lower()

                    if not orig_id:
                        orig_ih = fetch_one(
                            conn,
                            """
                            SELECT id, statement_start_date, statement_end_date FROM import_history
                            WHERE user_id = ? AND filename = ? AND imported_count > 0 AND id != ?
                            ORDER BY id ASC LIMIT 1
                            """,
                            (user_id, fname, effective_import_id),
                        )
                        if orig_ih:
                            orig_d = dict(orig_ih)
                            orig_id = int(orig_d["id"])
                            s_date = s_date or orig_d.get("statement_start_date")
                            e_date = e_date or orig_d.get("statement_end_date")
                        else:
                            m = re.search(r"(\d{4})(\d{2})(\d{2})_(\d{4})(\d{2})(\d{2})", fname)
                            if m:
                                hint_start = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                                hint_end = f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
                                s_date = s_date or hint_start
                                e_date = e_date or hint_end
                                t_match = fetch_one(
                                    conn,
                                    """
                                    SELECT source_import_id FROM transactions
                                    WHERE user_id = ? AND LOWER(source_provider) = ? AND txn_date >= ? AND txn_date <= ?
                                    GROUP BY source_import_id ORDER BY COUNT(*) DESC LIMIT 1
                                    """,
                                    (user_id, prov, hint_start, hint_end),
                                )
                                if t_match:
                                    orig_id = int(t_match["source_import_id"])

                    if orig_id:
                        effective_import_id = int(orig_id)
                        if not eff_start_date and s_date:
                            eff_start_date = s_date
                        if not eff_end_date and e_date:
                            eff_end_date = e_date

    sql = """
        SELECT id, txn_date, merchant, amount, direction, category, status,
               upi_reference, source_provider, source_import_id, notes
        FROM transactions
        WHERE user_id = ?
    """
    params: list[Any] = [user_id]
    if eff_start_date:
        sql += " AND txn_date >= ?"
        params.append(eff_start_date)
    if eff_end_date:
        sql += " AND txn_date <= ?"
        params.append(eff_end_date)
    if direction:
        sql += " AND LOWER(direction) = ?"
        params.append(direction.lower().strip())
    if category and category.lower() not in {"all", "all categories", "none", ""}:
        sql += " AND category = ?"
        params.append(category)
    if effective_import_id is not None:
        sql += " AND source_import_id = ?"
        params.append(int(effective_import_id))
    if source_provider and source_provider.lower() not in {"all", "all providers", "none", ""}:
        providers = [p.strip().lower() for p in source_provider.split(",") if p.strip()]
        if len(providers) == 1:
            sql += " AND LOWER(source_provider) = ?"
            params.append(providers[0])
        elif len(providers) > 1:
            placeholders = ",".join("?" for _ in providers)
            sql += f" AND LOWER(source_provider) IN ({placeholders})"
            params.extend(providers)
    if search and search.strip():
        sql += " AND (merchant LIKE ? OR upi_reference LIKE ? OR notes LIKE ?)"
        s_pat = f"%{search.strip()}%"
        params.extend([s_pat, s_pat, s_pat])
    sql += " ORDER BY txn_date DESC, id DESC"
    rows = fetch_all(conn, sql, params)
    if not rows:
        return pd.DataFrame()
    if isinstance(rows[0], sqlite3.Row) or isinstance(rows[0], dict):
        return pd.DataFrame([dict(r) for r in rows])
    cols = ["id", "txn_date", "merchant", "amount", "direction", "category", "status", "upi_reference", "source_provider", "source_import_id", "notes"]
    return pd.DataFrame(rows, columns=cols)


def get_user_imports(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    ih_cols = [r[1] for r in conn.execute("PRAGMA table_info(import_history)").fetchall()]
    extra_ih_cols = []
    if "original_import_id" in ih_cols:
        extra_ih_cols.append("ih.original_import_id")
    if "statement_start_date" in ih_cols:
        extra_ih_cols.append("ih.statement_start_date")
    if "statement_end_date" in ih_cols:
        extra_ih_cols.append("ih.statement_end_date")
    extra_ih_sql = (", " + ", ".join(extra_ih_cols)) if extra_ih_cols else ""

    sql = f"""
        SELECT ih.id, ih.source_type, ih.filename, ih.provider, ih.provider as source_provider,
               ih.imported_count, ih.skipped_count, ih.duplicate_count, ih.created_at
               {extra_ih_sql},
               MIN(t.txn_date) as t_start_date,
               MAX(t.txn_date) as t_end_date,
               COUNT(t.id) as active_transactions
        FROM import_history ih
        LEFT JOIN transactions t ON t.source_import_id = ih.id
        WHERE ih.user_id = ?
        GROUP BY ih.id
        ORDER BY ih.id DESC
    """
    rows = fetch_all(conn, sql, [user_id])
    imports = [dict(r) for r in rows] if rows else []

    # Map filename -> earliest import with active transactions
    orig_by_filename: dict[str, dict[str, Any]] = {}
    for imp in reversed(imports):  # oldest first
        fname = (imp.get("filename") or "").strip()
        if fname and (imp.get("active_transactions") or 0) > 0:
            if fname not in orig_by_filename:
                orig_by_filename[fname] = imp

    for imp in imports:
        fname = (imp.get("filename") or "").strip()
        act_txns = imp.get("active_transactions") or 0
        dup_count = imp.get("duplicate_count") or 0
        prov = (imp.get("provider") or "").lower()

        stored_orig = imp.get("original_import_id")
        stored_start = imp.get("statement_start_date")
        stored_end = imp.get("statement_end_date")

        if act_txns == 0 and dup_count > 0:
            orig_id = stored_orig
            s_date = stored_start
            e_date = stored_end

            if not orig_id:
                orig = orig_by_filename.get(fname)
                if orig:
                    orig_id = orig["id"]
                    s_date = s_date or orig.get("statement_start_date") or orig.get("t_start_date")
                    e_date = e_date or orig.get("statement_end_date") or orig.get("t_end_date")
                else:
                    m = re.search(r"(\d{4})(\d{2})(\d{2})_(\d{4})(\d{2})(\d{2})", fname)
                    if m:
                        hint_start = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                        hint_end = f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
                        s_date = s_date or hint_start
                        e_date = e_date or hint_end
                        t_match = fetch_one(
                            conn,
                            """
                            SELECT source_import_id FROM transactions
                            WHERE user_id = ? AND LOWER(source_provider) = ? AND txn_date >= ? AND txn_date <= ?
                            GROUP BY source_import_id ORDER BY COUNT(*) DESC LIMIT 1
                            """,
                            (user_id, prov, hint_start, hint_end),
                        )
                        if t_match:
                            orig_id = t_match["source_import_id"]

            imp["original_import_id"] = orig_id or imp["id"]
            imp["is_duplicate_reupload"] = True
            imp["statement_start_date"] = s_date
            imp["statement_end_date"] = e_date
            imp["first_txn_date"] = s_date or imp.get("t_start_date")
            imp["last_txn_date"] = e_date or imp.get("t_end_date")
            imp["start_date"] = imp["first_txn_date"]
            imp["end_date"] = imp["last_txn_date"]
        else:
            imp["original_import_id"] = imp["id"]
            imp["is_duplicate_reupload"] = False
            imp["first_txn_date"] = stored_start or imp.get("t_start_date")
            imp["last_txn_date"] = stored_end or imp.get("t_end_date")
            imp["start_date"] = imp["first_txn_date"]
            imp["end_date"] = imp["last_txn_date"]

    return imports


def upsert_category_correction(
    conn: sqlite3.Connection, user_id: int, merchant: str, category: str
) -> None:
    pattern = merchant.strip().lower()
    execute(
        conn,
        """
        INSERT INTO category_corrections (user_id, merchant_pattern, category)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, merchant_pattern) DO UPDATE SET category = excluded.category
        """,
        (user_id, pattern, category),
    )


def _resolve_category(
    conn: sqlite3.Connection,
    user_id: int,
    merchant: str,
    direction: str = "debit",
    known_p2p_names: set[str] | None = None,
) -> str:
    clean = normalize_merchant_name(merchant)
    pattern = clean.lower()
    row = fetch_one(
        conn,
        """
        SELECT category FROM category_corrections
        WHERE user_id = ? AND (merchant_pattern = ? OR merchant_pattern = ?)
        """,
        (user_id, merchant.strip().lower(), pattern),
    )
    if row:
        return row["category"]

    user_row = fetch_one(conn, "SELECT username FROM users WHERE id = ?", (user_id,))
    username = user_row["username"] if user_row else None

    category, _ = classify_merchant(
        clean,
        direction=direction,
        username=username,
        known_p2p_names=known_p2p_names,
    )
    return category or UNCATEGORIZED


def import_parsed_transactions(
    conn: sqlite3.Connection,
    user_id: int,
    parsed: ParseResult,
    source_type: str,
    filename: str | None = None,
) -> dict[str, Any]:
    extracted = len(parsed.transactions)
    imported = skipped = invalid = duplicate = 0
    import_cur = execute(
        conn,
        """
        INSERT INTO import_history
        (user_id, source_type, filename, provider, imported_count, skipped_count,
         invalid_count, duplicate_count, warnings)
        VALUES (?, ?, ?, ?, 0, 0, 0, 0, ?)
        """,
        (
            user_id,
            source_type,
            filename,
            parsed.provider,
            json.dumps(parsed.warnings),
        ),
    )
    import_id = int(import_cur.lastrowid)

    provider_name = (parsed.provider or "pdf").lower().strip()
    occurrence_counter: dict[tuple[Any, ...], int] = {}
    matched_import_ids: dict[int, int] = {}

    valid_dates = [t.txn_date for t in parsed.transactions if t.txn_date]
    stmt_start = min(valid_dates) if valid_dates else None
    stmt_end = max(valid_dates) if valid_dates else None

    for txn in parsed.transactions:
        if txn.amount <= 0:
            invalid += 1
            continue

        upi = txn.upi_reference.strip() if txn.upi_reference and txn.upi_reference.strip() else None
        if upi:
            fp = f"upi:{provider_name}:{upi}"
            exists = fetch_one(
                conn,
                """
                SELECT id, source_import_id FROM transactions
                WHERE user_id = ? AND (fingerprint = ? OR (upi_reference = ? AND LOWER(source_provider) = ?))
                """,
                (user_id, fp, upi, provider_name),
            )
            if exists:
                duplicate += 1
                src_imp = exists["source_import_id"] if "source_import_id" in exists.keys() else None
                if src_imp:
                    matched_import_ids[src_imp] = matched_import_ids.get(src_imp, 0) + 1
                continue
        else:
            sig_key = (
                txn.txn_date,
                (txn.txn_time or "").strip(),
                f"{txn.amount:.2f}",
                (txn.merchant or "").lower().strip(),
                txn.direction,
            )
            occ = occurrence_counter.get(sig_key, 0)
            occurrence_counter[sig_key] = occ + 1
            fp = compute_transaction_fingerprint(txn, provider=provider_name, occurrence=occ)

            legacy_fp = hashlib.sha256(
                f"{provider_name}|{txn.txn_date}|{txn.amount:.2f}|{txn.merchant.lower()}|{txn.direction}".encode()
            ).hexdigest()
            legacy_unscoped = hashlib.sha256(
                f"|{txn.txn_date}|{txn.amount:.2f}|{txn.merchant.lower()}|{txn.direction}".encode()
            ).hexdigest()
            exists = fetch_one(
                conn,
                """
                SELECT id, source_import_id FROM transactions
                WHERE user_id = ? AND (fingerprint = ? OR notes = ? OR notes = ?)
                """,
                (user_id, fp, f"fp:{legacy_fp}", f"fp:{legacy_unscoped}"),
            )
            if exists:
                duplicate += 1
                src_imp = exists["source_import_id"] if "source_import_id" in exists.keys() else None
                if src_imp:
                    matched_import_ids[src_imp] = matched_import_ids.get(src_imp, 0) + 1
                continue

        hint = txn.raw_metadata.get("category_hint")
        category = hint if hint else _resolve_category(conn, user_id, txn.merchant, direction=txn.direction)
        notes = None if upi else fp

        try:
            execute(
                conn,
                """
                INSERT INTO transactions
                (user_id, txn_date, merchant, amount, direction, category, status,
                 upi_reference, source_provider, source_import_id, notes, fingerprint)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    txn.txn_date,
                    txn.merchant,
                    txn.amount,
                    txn.direction,
                    category,
                    txn.status,
                    upi,
                    parsed.provider,
                    import_id,
                    notes,
                    fp,
                ),
            )
            imported += 1
        except sqlite3.IntegrityError:
            # Enforced by database-level unique constraints
            duplicate += 1

    skipped += parsed.skipped
    invalid += parsed.invalid

    orig_id = import_id if imported > 0 else (
        max(matched_import_ids.items(), key=lambda x: x[1])[0] if matched_import_ids else None
    )

    ih_cols = [r[1] for r in conn.execute("PRAGMA table_info(import_history)").fetchall()]
    if "original_import_id" in ih_cols and "statement_start_date" in ih_cols:
        execute(
            conn,
            """
            UPDATE import_history
            SET imported_count = ?, skipped_count = ?, invalid_count = ?, duplicate_count = ?,
                original_import_id = ?, statement_start_date = ?, statement_end_date = ?
            WHERE id = ?
            """,
            (imported, skipped, invalid, duplicate, orig_id, stmt_start, stmt_end, import_id),
        )
    else:
        execute(
            conn,
            """
            UPDATE import_history
            SET imported_count = ?, skipped_count = ?, invalid_count = ?, duplicate_count = ?
            WHERE id = ?
            """,
            (imported, skipped, invalid, duplicate, import_id),
        )

    if imported > 0 and duplicate == 0 and invalid == 0:
        status = "completed"
        status_label = "Completed Successfully"
    elif imported > 0 and (duplicate > 0 or invalid > 0):
        status = "partial"
        status_label = f"Completed ({imported} new, {duplicate} duplicate(s) skipped)"
    elif imported == 0 and duplicate > 0:
        status = "all_duplicates"
        status_label = f"Skipped (All {duplicate} transactions are duplicates)"
    elif imported == 0 and invalid > 0:
        status = "invalid"
        status_label = f"Rejected ({invalid} invalid records)"
    elif extracted == 0:
        status = "empty"
        status_label = "No transactions found in statement"
    else:
        status = "completed"
        status_label = "Completed"

    return {
        "extracted": extracted,
        "total_extracted": extracted,
        "imported": imported,
        "inserted": imported,
        "imported_count": imported,
        "skipped": skipped,
        "skipped_count": skipped,
        "duplicate": duplicate,
        "duplicates_skipped": duplicate,
        "duplicate_count": duplicate,
        "invalid": invalid,
        "invalid_rejected": invalid,
        "invalid_count": invalid,
        "import_id": import_id,
        "original_import_id": orig_id,
        "statement_start_date": stmt_start,
        "statement_end_date": stmt_end,
        "is_duplicate_reupload": bool(imported == 0 and duplicate > 0),
        "provider": parsed.provider,
        "status": status,
        "status_label": status_label,
        "warnings": parsed.warnings,
    }


def import_csv_transactions(
    conn: sqlite3.Connection,
    user_id: int,
    df_or_bytes: pd.DataFrame | bytes,
    filename: str | None = None,
) -> dict[str, Any]:
    if isinstance(df_or_bytes, bytes):
        df = read_csv_bytes(df_or_bytes)
    else:
        df = df_or_bytes

    df = normalize_columns(df)

    parsed_txns: list[ParsedTransaction] = []
    invalid = 0
    rejected_rows: list[str] = []
    total_rows = len(df)

    for idx, row in df.iterrows():
        row_num = idx + 1
        try:
            date_iso = clean_date(row["date"])
        except Exception as exc:
            invalid += 1
            rejected_rows.append(f"Row {row_num}: Invalid date ({exc})")
            continue

        try:
            amount = clean_amount(row["amount"])
            if amount <= 0:
                invalid += 1
                rejected_rows.append(f"Row {row_num}: Non-positive amount ({amount})")
                continue
        except Exception as exc:
            invalid += 1
            rejected_rows.append(f"Row {row_num}: Invalid amount ({exc})")
            continue

        try:
            direction = clean_direction(row.get("type", "debit"))
            raw_details = str(row.get("details", "")).strip() or "Unknown"
            merchant = normalize_merchant_name(raw_details) or "Unknown"
            cat_hint = str(row.get("category", "")).strip() if "category" in row and pd.notna(row.get("category")) else ""
            upi = str(row.get("reference", "")).strip() if "reference" in row and pd.notna(row.get("reference")) else ""
            meta: dict = {}
            if cat_hint and cat_hint.lower() not in {"others", "uncategorized", "nan", "none"}:
                meta["category_hint"] = cat_hint

            txn = ParsedTransaction(
                txn_date=date_iso,
                txn_time=None,
                merchant=merchant,
                amount=amount,
                direction=direction,
                upi_reference=upi or None,
                raw_metadata=meta,
            )
            parsed_txns.append(txn)
        except Exception as exc:
            invalid += 1
            rejected_rows.append(f"Row {row_num}: Parse error ({exc})")

    result = ParseResult(
        provider="csv",
        transactions=parsed_txns,
        invalid=invalid,
        warnings=rejected_rows,
    )
    import_result = import_parsed_transactions(conn, user_id, result, "csv", filename)
    import_result["rows_read"] = total_rows
    import_result["valid_count"] = len(parsed_txns)
    import_result["invalid_reasons"] = rejected_rows
    return import_result


def create_manual_transaction(
    conn: sqlite3.Connection,
    user_id: int,
    txn_date: str,
    merchant: str,
    amount: float,
    direction: str,
    category: str | None = None,
    notes: str | None = None,
    source_provider: str = "manual",
) -> int:
    if not merchant or not merchant.strip():
        raise ValueError("Merchant name cannot be empty")
    if amount <= 0:
        raise ValueError("Amount must be positive")
    direction = direction.lower()
    if direction not in {"debit", "credit"}:
        raise ValueError("Direction must be debit or credit")
    cat = category or _resolve_category(conn, user_id, merchant)
    cur = execute(
        conn,
        """
        INSERT INTO transactions
        (user_id, txn_date, merchant, amount, direction, category, notes, source_provider)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, txn_date, merchant.strip(), amount, direction, cat, notes, source_provider or "manual"),
    )
    return int(cur.lastrowid)


insert_manual_transaction = create_manual_transaction


def update_transaction(
    conn: sqlite3.Connection,
    user_id: int,
    txn_id: int,
    updates: dict[str, Any],
) -> None:
    row = fetch_one(
        conn, "SELECT id, merchant FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id)
    )
    if not row:
        raise LookupError("Transaction not found")
    allowed = {"txn_date", "merchant", "amount", "direction", "category", "notes"}
    fields = {k: v for k, v in updates.items() if k in allowed and v is not None}
    if not fields:
        return
    if "category" in fields:
        merchant_name = str(fields.get("merchant", row["merchant"]))
        clean_m = normalize_merchant_name(merchant_name)
        new_cat = str(fields["category"])
        upsert_category_correction(conn, user_id, clean_m, new_cat)
        # Update other transactions for this user matching this exact merchant
        execute(
            conn,
            """
            UPDATE transactions
            SET category = ?, updated_at = datetime('now')
            WHERE user_id = ? AND (LOWER(TRIM(merchant)) = ? OR LOWER(TRIM(merchant)) = ?)
            """,
            (new_cat, user_id, merchant_name.strip().lower(), clean_m.lower()),
        )
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    params = list(fields.values()) + [txn_id, user_id]
    execute(
        conn,
        f"UPDATE transactions SET {set_clause}, updated_at = datetime('now') WHERE id = ? AND user_id = ?",
        params,
    )


def reclassify_user_transactions(conn: sqlite3.Connection, user_id: int) -> dict[str, int]:
    """
    Safely re-applies updated keyword and heuristic rules to a user's transactions,
    preserving all manual user category corrections.
    """
    corrections_rows = fetch_all(
        conn, "SELECT merchant_pattern, category FROM category_corrections WHERE user_id = ?", (user_id,)
    )
    corrections = {}
    for r in corrections_rows:
        if isinstance(r, sqlite3.Row) or isinstance(r, dict):
            corrections[str(r["merchant_pattern"]).lower()] = str(r["category"])
        else:
            corrections[str(r[0]).lower()] = str(r[1])

    user_row = fetch_one(conn, "SELECT username FROM users WHERE id = ?", (user_id,))
    username = None
    if user_row:
        username = user_row["username"] if (isinstance(user_row, sqlite3.Row) or isinstance(user_row, dict)) else user_row[0]

    # Detect reciprocal P2P merchants from the user's transaction history
    txns = fetch_all(
        conn,
        "SELECT id, merchant, amount, direction, category FROM transactions WHERE user_id = ?",
        (user_id,),
    )
    extracted_txns = []
    for t in txns:
        if isinstance(t, sqlite3.Row) or isinstance(t, dict):
            extracted_txns.append((t["id"], t["merchant"], float(t["amount"]), str(t["direction"]), str(t["category"])))
        else:
            extracted_txns.append((t[0], t[1], float(t[2]), str(t[3]), str(t[4])))

    debits = {normalize_merchant_name(t[1]).lower() for t in extracted_txns if t[3].lower() == "debit"}
    credits = {normalize_merchant_name(t[1]).lower() for t in extracted_txns if t[3].lower() == "credit"}
    reciprocal = debits.intersection(credits)

    updated_count = 0
    for t_id, merchant, amount, direction, category in extracted_txns:
        clean_m = normalize_merchant_name(merchant)
        pattern = clean_m.lower()
        orig_pattern = merchant.strip().lower()
        if pattern in corrections or orig_pattern in corrections:
            target_cat = corrections.get(pattern) or corrections.get(orig_pattern)
        else:
            target_cat, _ = classify_merchant(
                clean_m,
                direction=direction,
                username=username,
                known_p2p_names=reciprocal,
            )
            target_cat = target_cat or UNCATEGORIZED

        if target_cat != category or clean_m != merchant:
            execute(
                conn,
                "UPDATE transactions SET category = ?, merchant = ?, updated_at = datetime('now') WHERE id = ?",
                (target_cat, clean_m, t_id),
            )
            updated_count += 1

    return {"total": len(extracted_txns), "updated": updated_count}


def delete_transaction(conn: sqlite3.Connection, user_id: int, txn_id: int) -> None:
    cur = execute(
        conn, "DELETE FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id)
    )
    if cur.rowcount == 0:
        raise LookupError("Transaction not found")


def dashboard_summary(
    conn: sqlite3.Connection,
    user_id: int,
    selected_month: str | None = None,
    period: str | None = None,
    source_provider: str | None = None,
    source_import_id: int | None = None,
) -> dict[str, Any]:
    df = get_user_transactions(
        conn,
        user_id,
        source_provider=source_provider,
        source_import_id=source_import_id,
    )
    budget = fetch_one(
        conn,
        "SELECT monthly_income, monthly_budget FROM user_budgets WHERE user_id = ?",
        (user_id,),
    )
    if budget:
        income = float(budget["monthly_income"] if (isinstance(budget, sqlite3.Row) or isinstance(budget, dict)) else budget[0])
        monthly_budget = float(budget["monthly_budget"] if (isinstance(budget, sqlite3.Row) or isinstance(budget, dict)) else budget[1])
    else:
        income = 0.0
        monthly_budget = 0.0

    metrics = compute_period_metrics(
        df,
        selected_month=selected_month,
        period=period,
        user_monthly_income=income if income > 0 else None,
        user_monthly_budget=monthly_budget if monthly_budget > 0 else None,
    )
    metrics["income"] = income
    metrics["budget"] = monthly_budget
    # Backward-compatible keys
    metrics["net_expense"] = metrics["consumption_debit"]
    metrics["savings"] = metrics["estimated_savings"]

    # Category-wise budgets and utilization tracking
    cat_budgets = get_user_category_budgets(conn, user_id)
    metrics["category_budgets"] = cat_budgets
    cat_util = {}
    cat_totals = metrics.get("category_totals") or {}
    for cat_name, alloc in cat_budgets.items():
        spent = float(cat_totals.get(cat_name, 0.0))
        rem = round(alloc - spent, 2)
        u_pct = round((spent / alloc) * 100.0, 1) if alloc > 0 else 0.0
        cat_util[cat_name] = {
            "budget": alloc,
            "spent": spent,
            "remaining": rem,
            "utilization_pct": u_pct,
            "is_over": spent > alloc,
        }
    metrics["category_budget_utilization"] = cat_util

    if source_import_id is not None:
        metrics["requested_import_id"] = int(source_import_id)
        if not df.empty and "source_import_id" in df.columns:
            active_ids = df["source_import_id"].dropna().unique().tolist()
            if active_ids:
                metrics["active_import_id"] = int(active_ids[0])
                metrics["is_duplicate_reupload"] = bool(int(active_ids[0]) != int(source_import_id))
    return metrics


def set_user_budget(
    conn: sqlite3.Connection, user_id: int, monthly_income: float, monthly_budget: float
) -> None:
    if monthly_income < 0 or monthly_budget < 0:
        raise ValueError("Income and budget must be zero or positive")
    execute(
        conn,
        """
        INSERT INTO user_budgets (user_id, monthly_income, monthly_budget, updated_at)
        VALUES (?, ?, ?, datetime('now'))
        ON CONFLICT(user_id) DO UPDATE SET
            monthly_income = excluded.monthly_income,
            monthly_budget = excluded.monthly_budget,
            updated_at = datetime('now')
        """,
        (user_id, monthly_income, monthly_budget),
    )


def get_user_category_budgets(conn: sqlite3.Connection, user_id: int) -> dict[str, float]:
    """Retrieve saved category budget allocations for a user."""
    # Check if table exists
    has_table = fetch_one(
        conn, "SELECT name FROM sqlite_master WHERE type='table' AND name='category_budgets'"
    )
    if not has_table:
        return {}
    rows = fetch_all(
        conn,
        "SELECT category, allocated_amount FROM category_budgets WHERE user_id = ? ORDER BY category",
        (user_id,),
    )
    result = {}
    for r in rows:
        c = r["category"] if (isinstance(r, sqlite3.Row) or isinstance(r, dict)) else r[0]
        a = r["allocated_amount"] if (isinstance(r, sqlite3.Row) or isinstance(r, dict)) else r[1]
        result[str(c)] = float(a)
    return result


def set_user_category_budgets(
    conn: sqlite3.Connection,
    user_id: int,
    budgets: dict[str, float],
    overall_budget: float | None = None,
) -> None:
    """Save category budget allocations for a user, validating against non-negativity and overall budget."""
    for cat, amt in budgets.items():
        if float(amt) < 0:
            raise ValueError(f"Category budget for '{cat}' must be non-negative")
    total_allocated = sum(float(a) for a in budgets.values())
    if overall_budget is not None and overall_budget > 0:
        if total_allocated > overall_budget:
            raise ValueError(
                f"Total allocated category budgets (₹{total_allocated:,.0f}) exceed the overall monthly budget (₹{overall_budget:,.0f})"
            )
    execute(conn, "DELETE FROM category_budgets WHERE user_id = ?", (user_id,))
    for cat, amt in budgets.items():
        if float(amt) > 0:
            execute(
                conn,
                """
                INSERT INTO category_budgets (user_id, category, allocated_amount, updated_at)
                VALUES (?, ?, ?, datetime('now'))
                ON CONFLICT(user_id, category) DO UPDATE SET
                    allocated_amount = excluded.allocated_amount,
                    updated_at = datetime('now')
                """,
                (user_id, str(cat).strip(), float(amt)),
            )
