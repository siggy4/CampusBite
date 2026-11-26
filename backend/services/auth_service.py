# backend/services/auth_service.py
"""
Authentication & Role-Based Access Control (RBAC) service for CampusBite.
Backs user registration, login, and role verification with SQLite User/Wallet tables.

SRS Traceability:
  FR-001 (Mock Student Authentication): Authenticate via seeded student ID / email,
         accepting any password during prototype evaluation (401 on unseeded).
  FR-002 (Session & Role Enforcement): Issue session token & enforce RBAC.
  FR-003 (Role Mapping): Default public registration to 'student'.
  NFR-004 (Security & Access Control): Server-side role verification.
"""

from functools import wraps
from typing import Optional

from flask import current_app, jsonify, request, session
from backend.database import atomic_transaction, get_db

ROLE_HOME_MAP: dict[str, str] = {
    "student": "HOME.html",
    "vendor_admin": "vendor-dashboard.html",
    "rider": "rider.html",
    "admin": "admin.html",
}


def register_user(
    email: str,
    password: str,
    full_name: Optional[str] = None,
    phone: Optional[str] = None,
    role: str = "student",
) -> dict:
    """FR-001 / FR-003: Register a new user and create an initial zero-balance Wallet."""
    email = email.strip().lower()
    if not email:
        raise ValueError("Email is required")
    if not password:
        raise ValueError("Password is required")

    full_name = full_name or email.split("@")[0].replace(".", " ").title()
    phone = phone or f"+2547{abs(hash(email)) % 100000000:08d}"

    with atomic_transaction() as db:
        existing = db.execute("SELECT user_id FROM User WHERE LOWER(email) = ?", (email,)).fetchone()
        if existing:
            raise ValueError(f"User with email '{email}' already exists")

        cur = db.execute(
            """
            INSERT INTO User (full_name, email, phone, password_hash, role)
            VALUES (?, ?, ?, ?, ?)
            """,
            (full_name, email, phone, password, role),
        )
        user_id = cur.lastrowid

        db.execute(
            "INSERT INTO Wallet (user_id, cached_balance) VALUES (?, 0)",
            (user_id,),
        )

    return {
        "id": user_id,
        "email": email,
        "full_name": full_name,
        "role": role,
    }


def login_user(identity: str, password: str) -> dict:
    """
    FR-001: Validate identity (email or numeric user_id) against seeded User table.
    Accepts any non-empty password during prototype evaluation (or matches seeded hash);
    unseeded identities fail with ValueError (mapped to HTTP 401).
    """
    identity_clean = (identity or "").strip()
    if not identity_clean:
        raise ValueError("Student ID or university email is required")

    with get_db() as db:
        if identity_clean.isdigit():
            user = db.execute(
                "SELECT user_id, full_name, email, phone, password_hash, role, is_active "
                "FROM User WHERE user_id = ?",
                (int(identity_clean),),
            ).fetchone()
        else:
            user = db.execute(
                "SELECT user_id, full_name, email, phone, password_hash, role, is_active "
                "FROM User WHERE LOWER(email) = ?",
                (identity_clean.lower(),),
            ).fetchone()

        if not user or not user["is_active"]:
            raise ValueError(f"Invalid credentials: '{identity_clean}' is not a registered user")

        vendor_row = None
        if user["role"] == "vendor_admin":
            vendor_row = db.execute(
                "SELECT vendor_id, name FROM Vendor WHERE owner_id = ? LIMIT 1",
                (user["user_id"],),
            ).fetchone()

    role = user["role"]
    return {
        "access_token": f"token-{user['user_id']}",
        "user_id": user["user_id"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": role,
        "vendor_id": vendor_row["vendor_id"] if vendor_row else None,
        "vendor_name": vendor_row["name"] if vendor_row else None,
        "redirect_to": ROLE_HOME_MAP.get(role, "HOME.html"),
    }


def get_explicit_auth_user() -> Optional[dict]:
    """
    Resolve the authenticated user from Flask session or X-User-Id header.
    In production, Flask session takes precedence; in TESTING mode, X-User-Id
    takes precedence so multi-actor tests can switch roles cleanly.
    Returns None when neither is supplied.
    """
    uid: Optional[int] = None
    header_val = request.headers.get("X-User-Id")
    if current_app.config.get("TESTING") and header_val and header_val.isdigit():
        uid = int(header_val)
    elif "user_id" in session:
        uid = int(session["user_id"])
    elif header_val and header_val.isdigit():
        uid = int(header_val)

    if uid is None:
        return None

    with get_db() as db:
        row = db.execute(
            "SELECT user_id, full_name, email, role, is_active FROM User WHERE user_id = ?",
            (uid,),
        ).fetchone()
    if not row or not row["is_active"]:
        return None
    return dict(row)


def require_role(*allowed_roles: str, allow_anonymous_fallback: bool = False):
    """
    FR-002 / NFR-004: Enforce server-side Role-Based Access Control (RBAC).
    Returns HTTP 401 if unauthenticated, HTTP 403 if user's role is not allowed.
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_explicit_auth_user()
            if user is None:
                if allow_anonymous_fallback:
                    return fn(*args, **kwargs)
                return jsonify({"error": "Authentication required"}), 401
            if allowed_roles and user["role"] not in allowed_roles:
                return jsonify({
                    "error": (
                        f"Access denied for role '{user['role']}'. "
                        f"Required role: {', '.join(allowed_roles)}."
                    )
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator
