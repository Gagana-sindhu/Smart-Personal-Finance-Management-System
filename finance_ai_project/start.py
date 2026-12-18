"""Single-service startup script for Render deployment.

Starts the Flask API backend internally (unless API_BASE_URL points to an
external host) and the Streamlit dashboard on $PORT concurrently so Render's
port binding and health checks complete quickly.
"""

from __future__ import annotations

import importlib.util
import os
import signal
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _is_local_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in {"", "127.0.0.1", "localhost", "::1"}


def _stop_process(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    except OSError:
        pass


def main() -> int:
    streamlit_port = os.getenv("PORT", "8501").strip() or "8501"
    configured_api_base = os.getenv("API_BASE_URL", "").strip()
    start_local_backend = not configured_api_base or _is_local_url(configured_api_base)

    env = os.environ.copy()
    backend_proc: subprocess.Popen[bytes] | None = None
    streamlit_proc: subprocess.Popen[bytes] | None = None

    def _handle_signal(signum: int, _frame: object) -> None:
        print(f"[start.py] Received signal {signum}, shutting down...", flush=True)
        _stop_process(streamlit_proc)
        _stop_process(backend_proc)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        if start_local_backend:
            backend_port = os.getenv("API_PORT", "5000").strip() or "5000"
            if backend_port == streamlit_port:
                backend_port = str(int(streamlit_port) + 1)

            api_base = f"http://127.0.0.1:{backend_port}"
            env["API_HOST"] = "127.0.0.1"
            env["API_PORT"] = backend_port
            env["API_BASE_URL"] = api_base

            if os.name != "nt" and importlib.util.find_spec("gunicorn") is not None:
                backend_cmd = [
                    sys.executable,
                    "-m",
                    "gunicorn",
                    "wsgi:app",
                    "--bind",
                    f"127.0.0.1:{backend_port}",
                    "--workers",
                    "1",
                    "--threads",
                    "2",
                    "--timeout",
                    "120",
                ]
            elif importlib.util.find_spec("waitress") is not None:
                backend_cmd = [
                    sys.executable,
                    "-m",
                    "waitress",
                    f"--listen=127.0.0.1:{backend_port}",
                    "wsgi:app",
                ]
            else:
                backend_cmd = [sys.executable, "wsgi.py"]

            print(f"[start.py] Starting backend on {api_base} ...", flush=True)
            backend_proc = subprocess.Popen(backend_cmd, cwd=str(ROOT), env=env)
        else:
            print(f"[start.py] Using external backend at {configured_api_base}", flush=True)

        streamlit_cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "frontend/streamlit_app.py",
            "--server.address",
            "0.0.0.0",
            "--server.port",
            streamlit_port,
            "--server.headless",
            "true",
            "--server.fileWatcherType",
            "none",
            "--server.enableCORS",
            "false",
            "--server.enableXsrfProtection",
            "false",
            "--browser.gatherUsageStats",
            "false",
        ]

        print(f"[start.py] Starting Streamlit on 0.0.0.0:{streamlit_port} ...", flush=True)
        streamlit_proc = subprocess.Popen(streamlit_cmd, cwd=str(ROOT), env=env)

        while True:
            st_code = streamlit_proc.poll()
            if st_code is not None:
                print(f"[start.py] Streamlit exited with code {st_code}", flush=True)
                return st_code
            if backend_proc is not None:
                be_code = backend_proc.poll()
                if be_code is not None:
                    print(f"[start.py] Backend exited with code {be_code}", flush=True)
                    return be_code
            time.sleep(0.5)
    finally:
        _stop_process(streamlit_proc)
        _stop_process(backend_proc)


if __name__ == "__main__":
    raise SystemExit(main())
