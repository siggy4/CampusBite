# backend/routes/slots.py
"""
CampusBite Pickup Slots API Endpoints.

SRS Traceability:
  FR-010 (Capacity-Controlled Pickup Slots)
  TC-SLOT-01 (Capacity breach handling)
"""

from flask import Blueprint, jsonify, request
from backend.services.slot_service import allocate_slot, create_slot, get_slots_for_vendor

slots_bp = Blueprint("slots", __name__)


@slots_bp.route("", methods=["GET"])
def list_slots():
    """Return slots for a vendor via query param ?vendor_id=."""
    vendor_id = request.args.get("vendor_id", type=int)
    if not vendor_id:
        # Default to Pate Cafeteria (vendor_id=1)
        vendor_id = 1
    return jsonify(get_slots_for_vendor(vendor_id)), 200


@slots_bp.route("", methods=["POST"])
def add_slot():
    """Create a new pickup slot."""
    data = request.get_json(silent=True) or {}
    vendor_id = data.get("vendor_id", 1)
    slot_time = data.get("slot_time", "2026-11-24T14:00:00Z")
    capacity = int(data.get("capacity", 10))

    slot = create_slot(vendor_id=vendor_id, slot_time=slot_time, capacity=capacity)
    return jsonify(slot), 201


@slots_bp.route("/allocate", methods=["POST"])
def allocate():
    """FR-010: Atomically book a slot."""
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    slot_id = data.get("slot_id")
    amount = data.get("amount", 0)

    if not user_id or not slot_id:
        return jsonify({"error": "user_id and slot_id are required"}), 400

    try:
        allocation = allocate_slot(user_id=user_id, slot_id=slot_id, amount=amount)
    except ValueError as err:
        return jsonify({"error": str(err)}), 409

    return jsonify(allocation), 201
