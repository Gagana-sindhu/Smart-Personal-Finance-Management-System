"""Manual API smoke test for Smart Personal Finance Management System Flask backend."""

import requests

BASE = "http://127.0.0.1:5000"


def main():
    print("Testing Smart Personal Finance Management System Backend at", BASE)
    try:
        r = requests.get(f"{BASE}/health")
        print("1. Health check:", r.status_code, r.json())

        r = requests.post(
            f"{BASE}/api/auth/login",
            json={"username": "sindhu", "password": "password123"},
        )
        print("2. Login status:", r.status_code)
        if r.status_code == 200:
            token = r.json().get("token")
            headers = {"Authorization": f"Bearer {token}"}
            sum_r = requests.get(f"{BASE}/api/transactions/summary?period=all", headers=headers)
            print("3. Summary status:", sum_r.status_code, "Keys:", list(sum_r.json().keys()))
    except Exception as exc:
        print("Error connecting to backend:", exc)


if __name__ == "__main__":
    main()
