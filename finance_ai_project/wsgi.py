"""WSGI entrypoint for production application servers (Gunicorn, Waitress, uWSGI)."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is in sys.path
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import app  # noqa: E402

if __name__ == "__main__":
    from config.settings import settings
    app.run(host=settings.api_host, port=settings.api_port, debug=settings.flask_debug)
