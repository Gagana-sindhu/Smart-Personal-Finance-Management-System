"""Central application configuration (environment-driven)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass



def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _detect_tesseract() -> str | None:
    env_path = os.getenv("TESSERACT_CMD")
    if env_path and Path(env_path).is_file():
        return env_path
    import shutil
    which_path = shutil.which("tesseract")
    if which_path:
        return which_path
    common_windows_paths = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        Path(os.path.expanduser(r"~\AppData\Local\Programs\Tesseract-OCR\tesseract.exe")),
    ]
    for p in common_windows_paths:
        if p.is_file():
            return str(p)
    return None


@dataclass
class Settings:
    project_root: Path
    _database_path: Path
    _expense_model_path: Path
    _classifier_model_path: Path
    api_host: str
    api_port: int
    api_base_url: str
    flask_debug: bool
    secret_key: str
    max_upload_bytes: int
    session_ttl_hours: int
    log_level: str
    classifier_confidence_threshold: float
    tesseract_cmd: str | None = None
    ocr_enabled: bool = True
    ocr_dpi: int = 200

    @property
    def database_path(self) -> Path:
        raw = os.getenv("DATABASE_PATH")
        return Path(raw) if raw else self._database_path

    @property
    def expense_model_path(self) -> Path:
        raw = os.getenv("EXPENSE_MODEL_PATH")
        return Path(raw) if raw else self._expense_model_path

    @property
    def classifier_model_path(self) -> Path:
        raw = os.getenv("CLASSIFIER_MODEL_PATH")
        return Path(raw) if raw else self._classifier_model_path

    @classmethod
    def load(cls) -> Settings:
        root = Path(__file__).resolve().parent.parent
        db_path = Path(os.getenv("DATABASE_PATH", str(root / "data" / "finance.db")))
        expense_model = Path(
            os.getenv("EXPENSE_MODEL_PATH", str(root / "models" / "expense_model_v2.pkl"))
        )
        classifier_model = Path(
            os.getenv("CLASSIFIER_MODEL_PATH", str(root / "models" / "classifier_model.pkl"))
        )
        host = os.getenv("API_HOST", "127.0.0.1")
        port = int(os.getenv("API_PORT", "5000"))
        base_url = os.getenv("API_BASE_URL", f"http://{host}:{port}")
        return cls(
            project_root=root,
            _database_path=db_path,
            _expense_model_path=expense_model,
            _classifier_model_path=classifier_model,
            api_host=host,
            api_port=port,
            api_base_url=base_url,
            flask_debug=_env_bool("FLASK_DEBUG", False),
            secret_key=os.getenv("SECRET_KEY", "dev-change-me-in-production"),
            max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
            session_ttl_hours=int(os.getenv("SESSION_TTL_HOURS", "72")),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            classifier_confidence_threshold=float(
                os.getenv("CLASSIFIER_CONFIDENCE_THRESHOLD", "0.35")
            ),
            tesseract_cmd=_detect_tesseract(),
            ocr_enabled=_env_bool("OCR_ENABLED", True),
            ocr_dpi=int(os.getenv("OCR_DPI", "200")),
        )


settings = Settings.load()
