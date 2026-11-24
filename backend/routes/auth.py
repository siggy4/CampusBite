# backend/routes/auth.py
"""
CampusBite Authentication & Access Control Routes.

Assigned to: Francis Wango (ID: 165685)
SRS Traceability:
  FR-001 (Mock Student Authentication): Authenticate users via mock university IDP
         accepting seeded student ID / email and institutional domain.
  FR-002 (Session & Role Enforcement): Issue secure signed session token / cookie,
         enforce Role-Based Access Control (RBAC).
  FR-003 (Role Mapping): Assign 'student' role by default, with 'vendor_admin', 'rider',
         and 'admin' assigned via database seeding.
"""

from flask import Blueprint, jsonify, request, session
from backend.database import get_db

auth_bp = Blueprint("auth", __name__)


def get_current_user_id() -> int:
    """
    Extracts the active user_id from the session, authorization token,
    or fallback headers.

    Francis: Hook this into your signed token / session verification logic.
    """
    # 1. Check Flask session
    if "user_id" in session:
        return int(session["user_id"])

    # 2. Check X-User-Id header (used by test client and API callers)
    header_val = request.headers.get("X-User-Id")
    if header_val and header_val.isdigit():
        return int(header_val)

    # 3. Check query param ?user_id=
    query_val = request.args.get("user_id")
    if query_val and query_val.isdigit():
        return int(query_val)

    # 4. Fallback default for prototype development (Student #1: Chanteez Mwangi)
    return 1


@auth_bp.post("/login")
def login():
    """
    FR-001 & FR-002: Login endpoint.
    Francis: Validate student email/password against User table and set session/token.
    """
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    with get_db() as db:
        if email:
            user = db.execute("SELECT * FROM User WHERE LOWER(email) = ?", (email,)).fetchone()
        else:
            user = db.execute("SELECT * FROM User WHERE user_id = 1").fetchone()

    if not user:
        return jsonify({"error": f"No user found with email '{email}'"}), 404

    # Set session
    session["user_id"] = user["user_id"]
    session["role"] = user["role"]

    return jsonify({
        "message": "Login successful",
        "token": f"token_user_{user['user_id']}",
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
    }), 200


@auth_bp.post("/logout")
def logout():
    """Clear session data."""
    session.clear()
    return jsonify({"message": "Logged out successfully"}), 200


@auth_bp.get("/me")
def get_current_user():
    """FR-002: Return currently authenticated user profile and wallet balance."""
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
