# backend/routes/auth_stub.py
"""
Mock authentication helper and routes for CampusBite.
Provides fallback / stub authentication so backend and demo features
are not blocked while Francis completes the production auth module.

SRS Traceability:
  FR-001 (Mock Student Authentication): accepts seeded student ID/email
         and any password during prototype evaluation.
  FR-002 (Session & Role Enforcement): returns mock session token and role.
"""

from flask import Blueprint, jsonify, request, session
from backend.database import get_db

auth_bp = Blueprint("auth", __name__)


def get_current_user_id() -> int:
    """
    Returns the currently active user_id.
    Checks:
      1. 'X-User-Id' HTTP header (e.g., from frontend or curl)
      2. session['user_id']
      3. Query parameter ?user_id=
      4. Default fallback to 1 (Chanteez Mwangi, Student)
    """
    # 1. Header
    header_val = request.headers.get("X-User-Id")
    if header_val and header_val.isdigit():
        return int(header_val)

    # 2. Session
    if "user_id" in session:
        return int(session["user_id"])

    # 3. Query param
    query_val = request.args.get("user_id")
    if query_val and query_val.isdigit():
        return int(query_val)

    # 4. Default fallback: Student user_id=1
    return 1


@auth_bp.post("/login")
def mock_login():
    """
    FR-001: Accepts seeded email and any password during prototype evaluation.
    Sets session and returns user info + mock token.
    """
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()

    with get_db() as db:
        if email:
            user = db.execute("SELECT * FROM User WHERE LOWER(email) = ?", (email,)).fetchone()
        else:
            # Default to student 1 if empty body
            user = db.execute("SELECT * FROM User WHERE user_id = 1").fetchone()

    if not user:
        return jsonify({"error": f"No user found with email '{email}'"}), 404

    session["user_id"] = user["user_id"]
    session["role"] = user["role"]

    return jsonify({
        "message": "Login successful (prototype mock auth)",
        "token": f"mock_token_{user['user_id']}",
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
    }), 200


@auth_bp.get("/me")
def get_current_user():
    """Returns currently authenticated user profile and wallet balance."""
    uid = get_current_user_id()
    with get_db() as db:
        user = db.execute("SELECT user_id, full_name, email, phone, role FROM User WHERE user_id = ?", (uid,)).fetchone()
        wallet = db.execute("SELECT cached_balance FROM Wallet WHERE user_id = ?", (uid,)).fetchone()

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
