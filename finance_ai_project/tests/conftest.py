from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def app(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("FLASK_DEBUG", "false")
    monkeypatch.setenv("EXPENSE_MODEL_PATH", str(ROOT / "models" / "expense_model_v2.pkl"))
    monkeypatch.setenv(
        "CLASSIFIER_MODEL_PATH", str(ROOT / "models" / "classifier_model.pkl")
    )

    from backend.services import ml_service

    ml_service.load_expense_model.cache_clear()
    ml_service.load_classifier_model.cache_clear()

    from backend.app import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.fixture()
def client(app):
    return app.test_client()
