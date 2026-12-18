import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check_db(path_str):
    path = ROOT / path_str
    print(f"=== DB: {path_str} (exists: {path.exists()}) ===")
    if not path.exists():
        return
    try:
        conn = sqlite3.connect(path)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [r[0] for r in cur.fetchall()]
        print("  Tables:", tables)
        for t in ["users", "transactions", "user_budgets", "category_corrections", "sessions"]:
            if t in tables:
                cur.execute(f"SELECT count(*) FROM {t}")
                print(f"    {t} count: {cur.fetchone()[0]}")
        if "users" in tables:
            cur.execute("SELECT id, username FROM users")
            print("    users:", cur.fetchall())
    except Exception as e:
        print("  Error:", e)


if __name__ == "__main__":
    check_db("data/finance.db")
    check_db("backend/finance.db")
    check_db("frontend/users.db")
