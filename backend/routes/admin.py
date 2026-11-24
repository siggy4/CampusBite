# backend/routes/admin.py
"""
CampusBite System Administration & Financial Audit Routes.

SRS Traceability:
  FR-025 (Administrative Operations — zone fee & policy config)
  FR-026 (Ledger Auditability & Reporting — balance reconciliation)
  NFR-002 / NFR-004 (RBAC restricted to 'admin')
"""

from flask import Blueprint, jsonify, request
from backend.database import atomic_transaction, get_db
from backend.models.ledger_model import verify_ledger_invariant
from backend.services.auth_service import require_role

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/overview")
@require_role("admin")
def get_admin_overview():
    """FR-025 / FR-026: Return system ledger audit, wallet invariant checks, zones, and recent orders."""
    with get_db() as db:
        wallets = db.execute(
            """
            SELECT w.wallet_id, w.user_id, u.full_name, u.email, u.role, w.cached_balance
              FROM Wallet w
              JOIN User u ON w.user_id = u.user_id
             ORDER BY w.user_id
            """
        ).fetchall()
        ledger = db.execute(
            """
            SELECT l.entry_id, l.wallet_id, u.full_name, l.order_id, l.entry_type,
                   l.amount, l.description, l.created_at
              FROM LedgerEntry l
              JOIN Wallet w ON l.wallet_id = w.wallet_id
              JOIN User u ON w.user_id = u.user_id
             ORDER BY l.entry_id DESC
             LIMIT 30
            """
        ).fetchall()
        zones = db.execute("SELECT * FROM Zone ORDER BY zone_type, name").fetchall()
        orders = db.execute(
            """
            SELECT o.order_id, u.full_name as student_name, v.name as vendor_name,
                   o.status, o.total_amount, o.created_at
              FROM OrderRecord o
              JOIN User u ON o.student_id = u.user_id
              JOIN Vendor v ON o.vendor_id = v.vendor_id
             ORDER BY o.order_id DESC
             LIMIT 20
            """
        ).fetchall()

    wallet_checks = [
        {
            "wallet_id": w["wallet_id"],
            "user_id": w["user_id"],
            "full_name": w["full_name"],
            "email": w["email"],
            "role": w["role"],
            "cached_balance": w["cached_balance"],
            "invariant_valid": verify_ledger_invariant(w["wallet_id"]),
        }
        for w in wallets
    ]

    return jsonify({
        "all_invariants_valid": all(w["invariant_valid"] for w in wallet_checks),
        "wallets": wallet_checks,
        "ledger": [dict(r) for r in ledger],
        "zones": [dict(z) for z in zones],
        "orders": [dict(o) for o in orders],
    }), 200


@admin_bp.patch("/zones/<int:zone_id>")
@require_role("admin")
def update_zone(zone_id: int):
    """FR-025: Allow admin to update a zone's delivery fee or zone_type."""
    data = request.get_json(silent=True) or {}
    with atomic_transaction() as db:
        zone = db.execute("SELECT * FROM Zone WHERE zone_id = ?", (zone_id,)).fetchone()
        if not zone:
            return jsonify({"error": f"Zone {zone_id} not found"}), 404

        new_fee = int(data.get("delivery_fee", zone["delivery_fee"]))
        new_type = data.get("zone_type", zone["zone_type"])
        if new_type not in ("reading_hub", "non_reading_hub"):
            return jsonify({"error": "Invalid zone_type"}), 400
        if new_type == "reading_hub":
            new_fee = 0

        db.execute(
            "UPDATE Zone SET delivery_fee = ?, zone_type = ? WHERE zone_id = ?",
            (new_fee, new_type, zone_id),
        )
        updated = db.execute("SELECT * FROM Zone WHERE zone_id = ?", (zone_id,)).fetchone()

    return jsonify(dict(updated)), 200
