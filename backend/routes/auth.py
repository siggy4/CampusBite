# backend/routes/auth.py
"""
CampusBite Authentication & Access Control Routes.

SRS Traceability:
  FR-001 (Mock Student Authentication)
  FR-002 (Session & Role Enforcement)
  FR-003 (Role Mapping)
"""

from flask import Blueprint, jsonify, request, session
from backend.services.auth_service import register_user, login_user
from backend.database import get_db

auth_bp = Blueprint("auth", __name__)


def get_current_user_id() -> int:
    """
    Returns the active user_id from session, header, or query param,
    defaulting gracefully to Student 1 (Chanteez Mwangi) for prototype calls.
    """
    if "user_id" in session:
        return int(session["user_id"])

    header_val = request.headers.get("X-User-Id")
    if header_val and header_val.isdigit():
        return int(header_val)

    query_val = request.args.get("user_id")
    if query_val and query_val.isdigit():
        return int(query_val)

    return 1


@auth_bp.route("/register", methods=["POST"])
def register():
    """FR-001 / FR-003: Register a new student user."""
    data = request.get_json(silent=True) or {}
    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"error": "email and password are required"}), 400

    try:
        user = register_user(
            email=email,
            password=password,
            full_name=data.get("full_name"),
            phone=data.get("phone"),
            role=data.get("role", "student"),
        )
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    return jsonify({"id": user["id"], "email": user["email"], "role": user["role"]}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    """FR-001 / FR-002: Authenticate and return access token."""
    data = request.get_json(silent=True) or {}
    email = data.get("email", "")
    password = data.get("password", "")

    try:
        user_info = login_user(email, password)
    except ValueError as err:
        return jsonify({"error": str(err)}), 401

    session["user_id"] = user_info["user_id"]
    session["role"] = user_info["role"]

    return jsonify({
        "access_token": user_info["access_token"],
        "token": user_info["access_token"],
        "user_id": user_info["user_id"],
        "email": user_info["email"],
        "full_name": user_info["full_name"],
        "role": user_info["role"],
    }), 200


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully"}), 200


@auth_bp.route("/me", methods=["GET"])
def get_current_user():
    """FR-002: Return current user profile and wallet balance."""
    uid = get_current_user_id()
    with get_db() as db:
        user = db.execute(
            "SELECT user_id, full_name, email, phone, role FROM User WHERE user_id = ?",
            (uid,),
        ).fetchone()
        wallet = db.execute(
            "SELECT cached_balance FROM Wallet WHERE user_id = ?",
            (uid,),
        ).fetchone()

    if not user:
        return jsonify({"error": "User not found"}), 404

    return jsonify({
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "phone": user["phone"],
        "role": user["role"],
        "wallet_balance": wallet["cached_balance"] if wallet else 0,
    }), 200
