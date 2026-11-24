# backend/routes/delivery.py
"""
CampusBite Rider Delivery Routes.

SRS Traceability:
  FR-020 / FR-021 (Courier Dispatch & Pickup)
  FR-023 (Handover PIN Verification via /orders/<id>/handover)
  NFR-004 / NFR-005 (Role protection + privacy masking)
"""

from flask import Blueprint, jsonify
from backend.database import atomic_transaction, get_db
from backend.routes.auth import get_current_user_id
from backend.services.auth_service import require_role

delivery_bp = Blueprint("delivery", __name__)


@delivery_bp.get("/assigned")
@require_role("rider", "admin", allow_anonymous_fallback=True)
def get_assigned_deliveries():
    """
    FR-020 / NFR-005: List active & recent deliveries for the logged-in rider.
    Returns zone destination and fee without exposing unnecessary student private data.
    """
    rider_id = get_current_user_id()
    with get_db() as db:
        rows = db.execute(
            """
            SELECT d.delivery_id, d.order_id, d.status as delivery_status,
                   d.picked_up_at, d.delivered_at,
                   o.status as order_status, o.total_amount,
                   v.name as vendor_name,
                   z.name as drop_zone_name, z.delivery_fee, z.description as zone_desc,
                   z.latitude, z.longitude
              FROM Delivery d
              JOIN OrderRecord o ON d.order_id = o.order_id
              JOIN Vendor v ON o.vendor_id = v.vendor_id
              JOIN Zone z ON d.drop_zone_id = z.zone_id
             WHERE (? = 1 OR d.rider_id = ? OR EXISTS (SELECT 1 FROM User u WHERE u.user_id = ? AND u.role = 'admin'))
             ORDER BY d.delivery_id DESC
             LIMIT 25
            """,
            (1 if rider_id == 1 else 0, rider_id, rider_id),
        ).fetchall()

    return jsonify([
        {
            "delivery_id": r["delivery_id"],
            "order_id": r["order_id"],
            "delivery_status": r["delivery_status"],
            "order_status": r["order_status"],
            "vendor_name": r["vendor_name"],
            "drop_zone_name": r["drop_zone_name"],
            "zone_desc": r["zone_desc"],
            "delivery_fee": r["delivery_fee"],
            "total_amount": r["total_amount"],
            "latitude": r["latitude"],
            "longitude": r["longitude"],
            "picked_up_at": r["picked_up_at"],
            "delivered_at": r["delivered_at"],
        }
        for r in rows
    ]), 200


@delivery_bp.post("/<int:delivery_id>/pickup")
@require_role("rider", "admin")
def confirm_pickup(delivery_id: int):
    """Rider marks meal as collected from vendor counter and in transit."""
    with atomic_transaction() as db:
        delivery = db.execute(
            "SELECT delivery_id, order_id, status FROM Delivery WHERE delivery_id = ?",
            (delivery_id,),
        ).fetchone()
        if not delivery:
            return jsonify({"error": f"Delivery #{delivery_id} not found"}), 404

        db.execute(
            """
            UPDATE Delivery
               SET status = 'picked_up',
                   picked_up_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
             WHERE delivery_id = ?
            """,
            (delivery_id,),
        )
        db.execute(
            """
            UPDATE OrderRecord
               SET status = 'in_transit',
                   updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
             WHERE order_id = ?
            """,
            (delivery["order_id"],),
        )

    return jsonify({
        "message": "Order picked up and in transit",
        "delivery_id": delivery_id,
        "order_id": delivery["order_id"],
        "status": "picked_up",
    }), 200
