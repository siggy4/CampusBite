# backend/routes/wallet.py
"""
CampusBite Wallet and Ledger API Endpoints.

SRS Traceability:
  FR-015 (Digital Wallet & Balance Tracking)
  FR-016 (Simulated Wallet Top-Up)
  FR-026 (Ledger Auditability & Reporting)
  TC-FIN-02 (Ledger Invariant Verification)
"""

from flask import Blueprint, jsonify, request
from backend.models.ledger_model import (
    get_ledger_history,
    get_wallet_by_user,
    topup,
    verify_ledger_invariant,
)
from backend.routes.auth_stub import get_current_user_id

wallet_bp = Blueprint("wallet", __name__)


@wallet_bp.get("/balance")
def get_balance():
    """
    FR-015: Return current authenticated user's wallet balance.
    Guarantees invariant: cached_balance == SUM(LedgerEntry.amount).
    """
    user_id = get_current_user_id()
    wallet = get_wallet_by_user(user_id)
    if not wallet:
        return jsonify({"error": f"No wallet found for user {user_id}"}), 404

    is_valid = verify_ledger_invariant(wallet.wallet_id)

    return jsonify({
        "wallet_id": wallet.wallet_id,
        "user_id": wallet.user_id,
        "cached_balance": wallet.cached_balance,
        "ledger_invariant_verified": is_valid,
        "updated_at": wallet.updated_at,
    }), 200


@wallet_bp.post("/topup")
def topup_wallet():
    """
    FR-016: Simulated wallet top-up without requiring external banking gateway.
    Inserts TOPUP LedgerEntry and updates Wallet.cached_balance atomically.
    """
    user_id = get_current_user_id()
    data = request.get_json(silent=True) or {}
    amount = data.get("amount")

    if not amount or not isinstance(amount, (int, float)) or amount <= 0:
        return jsonify({"error": "Top-up amount must be a positive integer"}), 400

    amount = int(amount)
    try:
        wallet, entry = topup(user_id, amount)
    except LookupError as err:
        return jsonify({"error": str(err)}), 404
    except Exception as exc:
        return jsonify({"error": f"Top-up failed: {str(exc)}"}), 500

    return jsonify({
        "message": f"Successfully credited KES {amount} to wallet",
        "wallet_id": wallet.wallet_id,
        "new_balance": wallet.cached_balance,
        "entry_id": entry.entry_id,
    }), 200


@wallet_bp.get("/history")
def wallet_history():
    """
    FR-026: Get append-only financial ledger history for current user's wallet.
    """
    user_id = get_current_user_id()
    wallet = get_wallet_by_user(user_id)
    if not wallet:
        return jsonify({"error": f"No wallet found for user {user_id}"}), 404

    entries = get_ledger_history(wallet.wallet_id)
    return jsonify({
        "wallet_id": wallet.wallet_id,
        "cached_balance": wallet.cached_balance,
        "entries": [
            {
                "entry_id": e.entry_id,
                "order_id": e.order_id,
                "entry_type": e.entry_type,
                "amount": e.amount,
                "description": e.description,
                "created_at": e.created_at,
            }
            for e in entries
        ],
    }), 200
