# backend/routes/vendors.py
"""
CampusBite Vendor Storefront, Menu & Kitchen Management API Endpoints.

SRS Traceability:
  FR-004 (Multi-Vendor Catalogs): Strathmore Cafeteria, Pate, Spring Olive, Upesi
  FR-005 (Dietary Filtering): Tagging vegetarian, vegan, lactose-free
  FR-006 (Live Vendor Inventory Management): Toggle stock availability
  FR-007 (Automatic Out-of-Stock Suppression)
"""

from flask import Blueprint, jsonify, request
from backend.database import atomic_transaction, get_db
from backend.services.auth_service import require_role
from backend.services.vendor_service import get_all_vendors, get_vendor_by_id, get_vendor_menu

vendors_bp = Blueprint("vendors", __name__)


@vendors_bp.route("", methods=["GET"])
def list_vendors():
    """FR-004: List all available food vendors."""
    return jsonify(get_all_vendors()), 200


@vendors_bp.route("/<int:vendor_id>", methods=["GET"])
def get_vendor(vendor_id: int):
    """Fetch details of a single vendor."""
    vendor = get_vendor_by_id(vendor_id)
    if not vendor:
        return jsonify({"error": f"Vendor {vendor_id} not found"}), 404
    return jsonify(vendor), 200


@vendors_bp.route("/<int:vendor_id>/menu", methods=["GET"])
def list_menu_items(vendor_id: int):
    """FR-004 / FR-005: List menu items for a vendor, with optional dietary filter."""
    dietary = request.args.get("dietary")
    items = get_vendor_menu(vendor_id, dietary=dietary)
    return jsonify(items), 200


@vendors_bp.route("/<int:vendor_id>/orders", methods=["GET"])
@require_role("vendor_admin", "admin")
def list_vendor_orders(vendor_id: int):
    """Return active and recent orders for this vendor's kitchen dashboard."""
    with get_db() as db:
        rows = db.execute(
            """
            SELECT o.order_id, o.student_id, o.drop_zone_id, z.name as drop_zone_name,
                   o.status, o.total_amount, o.created_at, o.updated_at,
                   s.slot_time
              FROM OrderRecord o
         LEFT JOIN Zone z ON o.drop_zone_id = z.zone_id
         LEFT JOIN PickupSlot s ON o.slot_id = s.slot_id
             WHERE o.vendor_id = ?
             ORDER BY o.order_id DESC
             LIMIT 30
            """,
            (vendor_id,),
        ).fetchall()

        orders_out = []
        for r in rows:
            items = db.execute(
                """
                SELECT m.name, oi.quantity, oi.unit_price
                  FROM OrderItem oi
                  JOIN MenuItem m ON oi.item_id = m.item_id
                 WHERE oi.order_id = ?
                """,
                (r["order_id"],),
            ).fetchall()
            orders_out.append({
                "order_id": r["order_id"],
                "status": r["status"],
                "drop_zone_name": r["drop_zone_name"] or "Counter Pickup",
                "slot_time": r["slot_time"],
                "total_amount": r["total_amount"],
                "items": [dict(i) for i in items],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            })

    return jsonify(orders_out), 200


@vendors_bp.route("/<int:vendor_id>/menu/<int:item_id>", methods=["PATCH"])
@require_role("vendor_admin", "admin")
def update_menu_item(vendor_id: int, item_id: int):
    """FR-006: Toggle item availability or update price in real time."""
    data = request.get_json(silent=True) or {}
    with atomic_transaction() as db:
        item = db.execute(
            "SELECT * FROM MenuItem WHERE item_id = ? AND vendor_id = ?",
            (item_id, vendor_id),
        ).fetchone()
        if not item:
            return jsonify({"error": f"MenuItem {item_id} not found for vendor {vendor_id}"}), 404

        is_available = int(bool(data["is_available"])) if "is_available" in data else item["is_available"]
        price = int(data.get("price", item["price"]))

        db.execute(
            "UPDATE MenuItem SET is_available = ?, price = ? WHERE item_id = ?",
            (is_available, price, item_id),
        )
        updated = db.execute("SELECT * FROM MenuItem WHERE item_id = ?", (item_id,)).fetchone()

    return jsonify({
        "id": updated["item_id"],
        "vendor_id": updated["vendor_id"],
        "name": updated["name"],
        "price": updated["price"],
        "is_available": bool(updated["is_available"]),
    }), 200
