import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
conn = sqlite3.connect(ROOT / "data" / "finance.db")
cur = conn.cursor()

print("--- Check User 1 Imports ---")
cur.execute("SELECT id, filename, source_type, provider, imported_count, duplicate_count, created_at FROM import_history WHERE user_id = 1 ORDER BY id DESC LIMIT 15")
for r in cur.fetchall():
    print(repr(r))

print("\n--- Check Feb 2026 Transactions Count ---")
cur.execute("SELECT count(*) FROM transactions WHERE txn_date >= '2026-02-01' AND txn_date <= '2026-02-28' AND user_id = 1")
print("Total Feb 2026 txns:", cur.fetchone()[0])

print("\n--- Check Feb 2026 by provider and import_id ---")
cur.execute("""
    SELECT source_provider, source_import_id, COUNT(*),
           SUM(CASE WHEN direction='debit' THEN amount ELSE 0 END),
           SUM(CASE WHEN direction='credit' THEN amount ELSE 0 END)
    FROM transactions
    WHERE txn_date >= '2026-02-01' AND txn_date <= '2026-02-28' AND user_id = 1
    GROUP BY source_provider, source_import_id
""")
for r in cur.fetchall():
    print(repr(r))

print("\n--- Check Google Pay imports in import_history ---")
cur.execute("""
    SELECT ih.id, ih.filename, ih.provider, ih.imported_count, ih.duplicate_count, ih.created_at,
           COUNT(t.id) as active_txns, MIN(t.txn_date), MAX(t.txn_date)
    FROM import_history ih
    LEFT JOIN transactions t ON t.source_import_id = ih.id
    WHERE ih.user_id = 1 AND ih.provider = 'google_pay'
    GROUP BY ih.id
    ORDER BY ih.id ASC
""")
for r in cur.fetchall():
    print(repr(r))

print("\n--- Check Google Pay transactions in DB by month ---")
cur.execute("""
    SELECT strftime('%Y-%m', txn_date) as m, source_import_id, COUNT(*),
           SUM(CASE WHEN direction='debit' THEN amount ELSE 0 END),
           SUM(CASE WHEN direction='credit' THEN amount ELSE 0 END)
    FROM transactions
    WHERE user_id = 1 AND source_provider = 'google_pay'
    GROUP BY m, source_import_id
    ORDER BY m ASC
""")
for r in cur.fetchall():
    print(repr(r))

conn.close()
