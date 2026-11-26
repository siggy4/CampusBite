# backend/routes/ledger.py
"""
CampusBite Ledger Endpoints.

SRS Traceability:
  FR-015 (Digital Wallet & Balance Tracking)
  NFR-002 (Ledger Invariant)
"""

from flask import Blueprint, jsonify, request
from backend.services.ledger_service import create_ledger_entry

ledger_bp = Blueprint("ledger", __name__)


@ledger_bp.route("", methods=["POST"])
def add_ledger():
    """Insert a new ledger transaction and atomically adjust user wallet balance."""
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    amount = data.get("amount")

    if user_id is None or amount is None:
        return jsonify({"error": "user_id and amount are required"}), 400

    entry = create_ledger_entry(
        user_id=int(user_id),
        slot_id=data.get("slot_id"),
        amount=int(amount),
    )
    return jsonify(entry), 201
