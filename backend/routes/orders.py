# backend/routes/orders.py
"""
CampusBite Orders and Handover Verification API Endpoints.

SRS Traceability:
  FR-010 (Capacity-Controlled Pickup Slots) -> HTTP 409 Conflict if full
  FR-012, FR-013, FR-014 (Zone validation & fee) -> HTTP 422 if reading_hub
  FR-017 (Atomic Debit at Checkout) -> BEGIN IMMEDIATE + EscrowHold
  FR-022 (Secure Customer Handover Code Generation) -> 4-digit code
  FR-023 (Handover Verification) -> HTTP 403 on mismatch, release escrow on match
  FR-024 (Client-Side Status Polling) -> GET /orders/<id>/status
"""

import random
from flask import Blueprint, jsonify, request
from backend.database import atomic_transaction, get_db
from backend.models.delivery_model import create_delivery
from backend.models.ledger_model import release_escrow
from backend.routes.auth import get_current_user_id
from backend.services.auth_service import get_explicit_auth_user, require_role
from backend.services.zone_validator import (
    ZoneValidationError,
    validate_drop_zone,
    validate_pin_coordinates,
)

orders_bp = Blueprint("orders", __name__)


@orders_bp.get("")
def list_orders():
    """List recent orders for the current user."""
    user_id = get_current_user_id()
    with get_db() as db:
        rows = db.execute(
            """
            SELECT o.order_id, o.vendor_id, v.name as vendor_name,
                   o.status, o.total_amount, o.handover_code, o.created_at
              FROM OrderRecord o
              JOIN Vendor v ON o.vendor_id = v.vendor_id
             WHERE o.student_id = ?
             ORDER BY o.order_id DESC
             LIMIT 10
            """,
            (user_id,),
        ).fetchall()

    return jsonify([
        {
            "order_id": r["order_id"],
            "vendor_id": r["vendor_id"],
            "vendor_name": r["vendor_name"],
            "status": r["status"],
            "total_amount": r["total_amount"],
            "handover_code": r["handover_code"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]), 200


@orders_bp.post("")
@require_role("student", "admin", allow_anonymous_fallback=True)
def place_order():
    """
    FR-010, FR-012, FR-013, FR-014, FR-017, FR-022:
    Place an order with:
    1. Zone validation (HTTP 422 for Silent Reading Zones, 404 for missing).
    2. Capacity check on PickupSlot (HTTP 409 Conflict when full).
    3. Atomic wallet balance verification & escrow hold creation.
    4. 4-digit Handover Code generation.
    """
    user_id = get_current_user_id()
    data = request.get_json(silent=True) or {}

    vendor_id = data.get("vendor_id")
    slot_id = data.get("slot_id")
    drop_zone_id = data.get("drop_zone_id")
    drop_lat = data.get("drop_lat")
    drop_lng = data.get("drop_lng")
    items = data.get("items", [])

    if not vendor_id or not items:
        return jsonify({"error": "vendor_id and items are required"}), 400

    # -----------------------------------------------------------------------
    # Step 1: Zone Validation (FR-012, FR-013, TC-ZONE-01, TC-ZONE-02)
    # -----------------------------------------------------------------------
    delivery_fee = 0
    if drop_zone_id is not None:
        zone_result = validate_drop_zone(drop_zone_id)
        if isinstance(zone_result, ZoneValidationError):
            return jsonify({
                "error": zone_result.reason,
                "zone_id": drop_zone_id,
            }), zone_result.http_status
        delivery_fee = zone_result.delivery_fee
    elif drop_lat is not None and drop_lng is not None:
        zone_result = validate_pin_coordinates(float(drop_lat), float(drop_lng))
        if isinstance(zone_result, ZoneValidationError):
            return jsonify({
                "error": zone_result.reason,
                "zone_id": zone_result.zone.zone_id if zone_result.zone else None,
            }), zone_result.http_status
        drop_zone_id = zone_result.zone.zone_id
        delivery_fee = zone_result.delivery_fee

    # -----------------------------------------------------------------------
    # Step 2: Atomic transaction for Capacity, Pricing, Order, Escrow (NFR-003)
    # -----------------------------------------------------------------------
    try:
        with atomic_transaction() as db:
            # 2a. Slot validation & capacity check (FR-010 / TC-SLOT-01)
            if slot_id is not None:
                slot_row = db.execute(
                    "SELECT slot_id, capacity, booked_count FROM PickupSlot WHERE slot_id = ?",
                    (slot_id,),
                ).fetchone()
                if not slot_row:
                    return jsonify({"error": f"Pickup slot {slot_id} not found"}), 404
                if slot_row["booked_count"] >= slot_row["capacity"]:
                    return jsonify({
                        "error": "Slot is fully booked. Choose another time.",
                        "slot_id": slot_id,
                        "capacity": slot_row["capacity"],
                        "booked_count": slot_row["booked_count"],
                    }), 409

            # 2b. Item verification & subtotal calculation
            subtotal = 0
            verified_items = []
            for item in items:
                item_id = item.get("item_id")
                qty = int(item.get("quantity", 1))
                if qty <= 0:
                    return jsonify({"error": "Quantity must be greater than zero"}), 400

                row = db.execute(
                    "SELECT item_id, vendor_id, name, price, is_available FROM MenuItem WHERE item_id = ?",
                    (item_id,),
                ).fetchone()
                if not row:
                    return jsonify({"error": f"MenuItem {item_id} not found"}), 404
                if row["vendor_id"] != vendor_id:
                    return jsonify({"error": f"Item {item_id} does not belong to vendor {vendor_id}"}), 400
                if not row["is_available"]:
                    return jsonify({"error": f"Item '{row['name']}' is currently out of stock"}), 400

                unit_price = row["price"]
                subtotal += unit_price * qty
                verified_items.append((item_id, qty, unit_price))

            total_amount = subtotal + delivery_fee

            # 2c. Check student wallet balance (FR-017)
            wallet_row = db.execute(
                "SELECT wallet_id, cached_balance FROM Wallet WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if not wallet_row:
                return jsonify({"error": f"No wallet found for user {user_id}"}), 404

            if wallet_row["cached_balance"] < total_amount:
                return jsonify({
                    "error": (
                        f"Insufficient wallet balance. Total order cost is KES {total_amount}, "
                        f"but your wallet balance is KES {wallet_row['cached_balance']}. "
                        "Please top up your wallet."
                    ),
                    "required_amount": total_amount,
                    "current_balance": wallet_row["cached_balance"],
                }), 400

            # 2d. Generate 4-digit Handover Code (FR-022, BR-004)
            handover_code = f"{random.randint(1000, 9999):04d}"

            # 2e. Create OrderRecord
            cur = db.execute(
                """
                INSERT INTO OrderRecord (
                    student_id, vendor_id, slot_id, drop_zone_id,
                    status, handover_code, total_amount
                ) VALUES (?, ?, ?, ?, 'confirmed', ?, ?)
                """,
                (user_id, vendor_id, slot_id, drop_zone_id, handover_code, total_amount),
            )
            order_id = cur.lastrowid

            # 2f. Create OrderItems
            for item_id, qty, unit_price in verified_items:
                db.execute(
                    """
                    INSERT INTO OrderItem (order_id, item_id, quantity, unit_price)
                    VALUES (?, ?, ?, ?)
                    """,
                    (order_id, item_id, qty, unit_price),
                )

            # 2g. Increment slot booked_count
            if slot_id is not None:
                db.execute(
                    "UPDATE PickupSlot SET booked_count = booked_count + 1 WHERE slot_id = ?",
                    (slot_id,),
                )

            # 2h. Ring-fence funds in Escrow (FR-017) & append DEBIT_ESCROW ledger entry
            wallet_id = wallet_row["wallet_id"]
            db.execute(
                """
                INSERT INTO LedgerEntry (wallet_id, order_id, entry_type, amount, description)
                VALUES (?, ?, 'DEBIT_ESCROW', ?, ?)
                """,
                (wallet_id, order_id, -total_amount, f"Escrow hold for order #{order_id}: KES {total_amount}"),
            )
            db.execute(
                """
                UPDATE Wallet
                   SET cached_balance = cached_balance - ?,
                       updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                 WHERE wallet_id = ?
                """,
                (total_amount, wallet_id),
            )
            db.execute(
                """
                INSERT INTO EscrowHold (order_id, wallet_id, amount, status)
                VALUES (?, ?, ?, 'held')
                """,
                (order_id, wallet_id, total_amount),
            )

            # 2i. Assign Delivery record if drop_zone specified (FR-016)
            if drop_zone_id is not None:
                # Default to courier user_id 7 or 3 (Peter or James Courier)
                rider_row = db.execute("SELECT user_id FROM User WHERE role = 'rider' LIMIT 1").fetchone()
                rider_id = rider_row["user_id"] if rider_row else 7
                db.execute(
                    """
                    INSERT INTO Delivery (order_id, rider_id, drop_zone_id, status)
                    VALUES (?, ?, ?, 'assigned')
                    """,
                    (order_id, rider_id, drop_zone_id),
                )

    except Exception as exc:
        return jsonify({"error": f"Failed to place order: {str(exc)}"}), 500

    return jsonify({
        "message": "Order placed and payment escrowed successfully",
        "order_id": order_id,
        "status": "confirmed",
        "handover_code": handover_code,
        "subtotal_kes": subtotal,
        "delivery_fee_kes": delivery_fee,
        "total_amount_kes": total_amount,
    }), 201


@orders_bp.get("/<int:order_id>")
def get_order_detail(order_id: int):
    """Fetch complete order details and current status."""
    with get_db() as db:
        order = db.execute(
            """
            SELECT o.*, v.name as vendor_name, z.name as drop_zone_name, z.zone_type
              FROM OrderRecord o
              JOIN Vendor v ON o.vendor_id = v.vendor_id
         LEFT JOIN Zone z ON o.drop_zone_id = z.zone_id
             WHERE o.order_id = ?
            """,
            (order_id,),
        ).fetchone()

        if not order:
            return jsonify({"error": f"Order #{order_id} not found"}), 404

        items = db.execute(
            """
            SELECT oi.*, m.name, m.category
              FROM OrderItem oi
              JOIN MenuItem m ON oi.item_id = m.item_id
             WHERE oi.order_id = ?
            """,
            (order_id,),
        ).fetchall()

        escrow = db.execute(
            "SELECT * FROM EscrowHold WHERE order_id = ?",
            (order_id,),
        ).fetchone()

    return jsonify({
        "order_id": order["order_id"],
        "student_id": order["student_id"],
        "vendor_id": order["vendor_id"],
        "vendor_name": order["vendor_name"],
        "drop_zone_id": order["drop_zone_id"],
        "drop_zone_name": order["drop_zone_name"],
        "status": order["status"],
        "handover_code": order["handover_code"],
        "total_amount": order["total_amount"],
        "escrow_status": escrow["status"] if escrow else None,
        "items": [
            {
                "item_id": it["item_id"],
                "name": it["name"],
                "quantity": it["quantity"],
                "unit_price": it["unit_price"],
                "subtotal": it["quantity"] * it["unit_price"],
            }
            for it in items
        ],
        "created_at": order["created_at"],
        "updated_at": order["updated_at"],
    }), 200


@orders_bp.get("/<int:order_id>/status")
def poll_order_status(order_id: int):
    """
    FR-024: 4-second short-poll endpoint called via JavaScript Fetch API.
    Lightweight response returning order state transitions.
    """
    with get_db() as db:
        row = db.execute(
            "SELECT order_id, status, updated_at FROM OrderRecord WHERE order_id = ?",
            (order_id,),
        ).fetchone()

    if not row:
        return jsonify({"error": f"Order #{order_id} not found"}), 404

    return jsonify({
        "order_id": row["order_id"],
        "status": row["status"],
        "updated_at": row["updated_at"],
    }), 200


@orders_bp.post("/<int:order_id>/status")
@require_role("vendor_admin", "rider", "admin")
def update_order_status(order_id: int):
    """
    FR-024 / §2.3: Vendor or Rider advances order status ('confirmed' -> 'ready' -> 'in_transit').
    Picked up by student's 4-second Fetch API short-poll.
    """
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status", "")).strip()
    allowed_statuses = {"pending", "confirmed", "ready", "in_transit", "cancelled"}
    if new_status not in allowed_statuses:
        return jsonify({"error": f"Invalid status '{new_status}'"}), 400

    with atomic_transaction() as db:
        row = db.execute("SELECT order_id FROM OrderRecord WHERE order_id = ?", (order_id,)).fetchone()
        if not row:
            return jsonify({"error": f"Order #{order_id} not found"}), 404
        db.execute(
            """
            UPDATE OrderRecord
               SET status = ?,
                   updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
             WHERE order_id = ?
            """,
            (new_status, order_id),
        )

    return jsonify({"order_id": order_id, "status": new_status}), 200


# ===========================================================================
# Priority 3: Handover Verification & Escrow Release (FR-023, BR-004, TC-DELV-01)
# ===========================================================================

@orders_bp.post("/<int:order_id>/handover")
def verify_handover(order_id: int):
    """
    FR-023 / TC-DELV-01 / BR-004:
    Courier verifies customer's 4-digit Handover Code.
    - Enforces RBAC when caller is authenticated: 'student' is blocked with 403.
    - If code does NOT match: HTTP 403 Forbidden (Escrow NOT released).
    - If code matches: Order marked 'delivered', Escrow released to vendor.
    """
    auth_user = get_explicit_auth_user()
    if auth_user is not None and auth_user["role"] not in ("rider", "vendor_admin", "admin"):
        return jsonify({
            "error": f"Access denied for role '{auth_user['role']}'. Only riders or vendor staff can confirm handover."
        }), 403

    data = request.get_json(silent=True) or {}
    submitted_code = str(data.get("handover_code", "")).strip()

    if not submitted_code:
        return jsonify({"error": "handover_code is required"}), 400

    with get_db() as db:
        order = db.execute(
            "SELECT * FROM OrderRecord WHERE order_id = ?",
            (order_id,),
        ).fetchone()

        if not order:
            return jsonify({"error": f"Order #{order_id} not found"}), 404

        if order["status"] == "delivered":
            return jsonify({"error": "Order is already marked as delivered"}), 400

        # Handover code mismatch guard (TC-DELV-01)
        if order["handover_code"] != submitted_code:
            return jsonify({
                "error": "Invalid handover code. Escrow NOT released. Courier cannot complete delivery.",
                "order_id": order_id,
            }), 403

        # Code matched: look up vendor owner to credit funds
        vendor = db.execute(
            "SELECT owner_id FROM Vendor WHERE vendor_id = ?",
            (order["vendor_id"],),
        ).fetchone()
        if not vendor:
            return jsonify({"error": f"Vendor #{order['vendor_id']} owner not found"}), 500
        vendor_owner_id = vendor["owner_id"]

    # Release escrow atomically
    try:
        release_escrow(order_id, vendor_owner_id)

        # Update order status to 'delivered'
        with atomic_transaction() as db:
            db.execute(
                """
                UPDATE OrderRecord
                   SET status = 'delivered',
                       updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                 WHERE order_id = ?
                """,
                (order_id,),
            )
            db.execute(
                """
                UPDATE Delivery
                   SET status = 'delivered',
                       delivered_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                 WHERE order_id = ?
                """,
                (order_id,),
            )
    except Exception as exc:
        return jsonify({"error": f"Failed to release escrow: {str(exc)}"}), 500

    return jsonify({
        "message": "Handover code verified successfully. Escrow funds released to vendor.",
        "order_id": order_id,
        "status": "delivered",
    }), 200
