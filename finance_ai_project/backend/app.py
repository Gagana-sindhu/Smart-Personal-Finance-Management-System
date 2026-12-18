"""Flask application factory."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from flask import Flask, jsonify

# Ensure project root is on sys.path when running as script.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database import init_db  # noqa: E402
from backend.routes import register_routes  # noqa: E402
from backend.services.ml_service import ModelLoadError, load_expense_model  # noqa: E402
from config.settings import settings  # noqa: E402


def create_app() -> Flask:
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
    init_db()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = settings.secret_key
    app.config["MAX_CONTENT_LENGTH"] = settings.max_upload_bytes

    register_routes(app)

    @app.errorhandler(413)
    def too_large(_exc):
        return jsonify({"error": "Upload too large"}), 413

    if os.getenv("PRELOAD_MODELS", "false").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            load_expense_model()
            logging.info("Expense prediction model loaded")
        except ModelLoadError as exc:
            logging.warning("%s", exc)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host=settings.api_host, port=settings.api_port, debug=settings.flask_debug)
