# backend/routes/admin.py
"""
CampusBite System Administration & Financial Audit Routes.

SRS Traceability:
  FR-025 (Administrative Operations — zone fee & policy config)
  FR-026 (Ledger Auditability & Reporting — balance reconciliation)
  NFR-002 / NFR-004 (RBAC restricted to 'admin')
"""

import json
from pathlib import Path
from flask import Blueprint, jsonify, request
from backend.database import atomic_transaction, get_db
from backend.models.ledger_model import verify_ledger_invariant
from backend.services.auth_service import require_role

admin_bp = Blueprint("admin", __name__)
CALIBRATED_ZONES_PATH = Path(__file__).resolve().parent.parent.parent / "scripts" / "zones_calibrated.json"


def _fetch_zones_for_seed(db) -> list[dict]:
    """Fetch all Zone rows sorted deterministically (Silent Reading Zones first, then Hubs by fee)."""
    rows = db.execute(
        """
        SELECT zone_id, name, zone_type, delivery_fee, latitude, longitude, description
          FROM Zone
         ORDER BY
            CASE zone_type WHEN 'reading_hub' THEN 0 ELSE 1 END,
            delivery_fee ASC,
            zone_id ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _format_zones_python(zones: list[dict]) -> str:
    """Render calibrated zones as copy-pasteable ZONES tuples for scripts/seed_db.py."""
    lines = ["ZONES = ["]
    for z in zones:
        lat = round(float(z["latitude"]), 6) if z["latitude"] is not None else None
        lng = round(float(z["longitude"]), 6) if z["longitude"] is not None else None
        lines.append(
            f'    ({z["name"]!r}, {z["zone_type"]!r}, {int(z["delivery_fee"])}, '
            f'{lat!r}, {lng!r}, {z["description"] or ""!r}),'
        )
    lines.append("]")
    return "\n".join(lines)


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
    """FR-025: Allow admin to calibrate a zone's coordinates, delivery fee, zone_type, or description."""
    data = request.get_json(silent=True) or {}
    with atomic_transaction() as db:
        zone = db.execute("SELECT * FROM Zone WHERE zone_id = ?", (zone_id,)).fetchone()
        if not zone:
            return jsonify({"error": f"Zone {zone_id} not found"}), 404

        try:
            new_fee = int(data.get("delivery_fee", zone["delivery_fee"]))
        except (TypeError, ValueError):
            return jsonify({"error": "delivery_fee must be an integer"}), 400
        if new_fee < 0:
            return jsonify({"error": "delivery_fee cannot be negative"}), 400

        new_type = data.get("zone_type", zone["zone_type"])
        if new_type not in ("reading_hub", "non_reading_hub"):
            return jsonify({"error": "Invalid zone_type"}), 400
        if new_type == "reading_hub":
            new_fee = 0

        new_lat = zone["latitude"]
        new_lng = zone["longitude"]
        if "latitude" in data and data["latitude"] is not None:
            try:
                new_lat = round(float(data["latitude"]), 6)
            except (TypeError, ValueError):
                return jsonify({"error": "latitude must be a valid number"}), 400
            if not (-90.0 <= new_lat <= 90.0):
                return jsonify({"error": "latitude must be between -90 and 90"}), 400

        if "longitude" in data and data["longitude"] is not None:
            try:
                new_lng = round(float(data["longitude"]), 6)
            except (TypeError, ValueError):
                return jsonify({"error": "longitude must be a valid number"}), 400
            if not (-180.0 <= new_lng <= 180.0):
                return jsonify({"error": "longitude must be between -180 and 180"}), 400

        new_desc = zone["description"]
        if "description" in data and data["description"] is not None:
            new_desc = str(data["description"]).strip() or zone["description"]

        db.execute(
            """
            UPDATE Zone
               SET delivery_fee = ?, zone_type = ?, latitude = ?, longitude = ?, description = ?
             WHERE zone_id = ?
            """,
            (new_fee, new_type, new_lat, new_lng, new_desc, zone_id),
        )
        updated = db.execute("SELECT * FROM Zone WHERE zone_id = ?", (zone_id,)).fetchone()

    return jsonify(dict(updated)), 200


@admin_bp.get("/zones/export-seed")
@require_role("admin")
def export_calibrated_zones():
    """FR-025 (Admin only): Export current DB zones as JSON and Python seed tuples."""
    with get_db() as db:
        zones = _fetch_zones_for_seed(db)

    return jsonify({
        "count": len(zones),
        "zones": zones,
        "python_code": _format_zones_python(zones),
    }), 200


@admin_bp.post("/zones/sync-seed")
@require_role("admin")
def sync_calibrated_zones_to_seed():
    """
    FR-025 (Admin only): Persist calibrated zone coordinates into scripts/zones_calibrated.json
    so future seed_db runs preserve admin-calibrated positions.
    """
    with get_db() as db:
        zones = _fetch_zones_for_seed(db)

    CALIBRATED_ZONES_PATH.parent.mkdir(parents=True, exist_ok=True)
    CALIBRATED_ZONES_PATH.write_text(json.dumps(zones, indent=2) + "\n", encoding="utf-8")

    return jsonify({
        "message": "Calibrated zones saved to seed file successfully.",
        "saved_path": str(CALIBRATED_ZONES_PATH),
        "count": len(zones),
        "zones": zones,
        "python_code": _format_zones_python(zones),
    }), 200
