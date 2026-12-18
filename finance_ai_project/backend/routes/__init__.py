from flask import Blueprint

from backend.routes.auth import auth_bp
from backend.routes.health import health_bp
from backend.routes.predict import predict_bp
from backend.routes.transactions import transactions_bp


def register_routes(app):
    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(transactions_bp, url_prefix="/api/transactions")
    app.register_blueprint(predict_bp, url_prefix="/api/predict")
