from flask import Blueprint, jsonify

health_bp = Blueprint("health", __name__)


@health_bp.get("/")
def home():
    return jsonify({"status": "ok", "service": "finance-ai-backend"})


@health_bp.get("/health")
def health():
    return jsonify({"status": "healthy"})
