from flask import Blueprint, jsonify, request

from backend.database import fetch_one, get_connection
from backend.services.auth_service import AuthError, login_user, logout_user, register_user, resolve_user

auth_bp = Blueprint("auth", __name__)


@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True) or {}
    username = data.get("username")
    password = data.get("password")
    try:
        with get_connection() as conn:
            user_id = register_user(conn, username, password)
        return jsonify({"message": "registered", "user_id": user_id}), 201
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    try:
        with get_connection() as conn:
            user_id, token = login_user(conn, data.get("username"), data.get("password"))
        return jsonify({"user_id": user_id, "token": token})
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@auth_bp.get("/me")
def me():
    token = _extract_token()
    if not token:
        return jsonify({"error": "Authentication required"}), 401
    try:
        with get_connection() as conn:
            user_id = resolve_user(conn, token)
            user_row = fetch_one(conn, "SELECT id, username FROM users WHERE id = ?", (user_id,))
            if not user_row:
                return jsonify({"error": "User not found"}), 404
            return jsonify({
                "user_id": int(user_row["id"]),
                "username": str(user_row["username"]),
            })
    except AuthError as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@auth_bp.post("/logout")
def logout():
    token = _extract_token()
    if token:
        with get_connection() as conn:
            logout_user(conn, token)
    return jsonify({"message": "logged_out"})


def _extract_token() -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth.split(" ", 1)[1].strip()
    return request.headers.get("X-Session-Token")
