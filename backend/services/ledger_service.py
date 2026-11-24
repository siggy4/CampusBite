# backend/services/ledger_service.py
"""
Ledger & Escrow Service for CampusBite.
Backs financial entries with SQLite LedgerEntry and Wallet tables.

SRS Traceability:
  FR-015 (Digital Wallet & Balance Tracking)
  FR-017 (Atomic Debit at Checkout)
  NFR-002 (Wallet.cached_balance == SUM(LedgerEntry) invariant)
"""

from typing import Optional
from backend.database import atomic_transaction, get_db


def create_ledger_entry(user_id: int, slot_id: Optional[int] = None, amount: int = 0) -> dict:
    """
    FR-015: Atomically insert a LedgerEntry and update the user's cached_balance.
    Maintains the double-entry invariant: cached_balance == SUM(LedgerEntry.amount).
    """
    entry_type = "TOPUP" if amount >= 0 else "DEBIT_ESCROW"

    with atomic_transaction() as db:
        wallet = db.execute("SELECT wallet_id, cached_balance FROM Wallet WHERE user_id = ?", (user_id,)).fetchone()
        if not wallet:
            cur = db.execute("INSERT INTO Wallet (user_id, cached_balance) VALUES (?, 0)", (user_id,))
            wallet_id = cur.lastrowid
            current_bal = 0
        else:
            wallet_id = wallet["wallet_id"]
            current_bal = wallet["cached_balance"]

        # Insert entry
        cur = db.execute(
            """
            INSERT INTO LedgerEntry (wallet_id, entry_type, amount, description)
            VALUES (?, ?, ?, ?)
            """,
            (wallet_id, entry_type, amount, f"Ledger entry (slot_id={slot_id})"),
        )
        entry_id = cur.lastrowid

        # Update wallet cached_balance
        db.execute(
            "UPDATE Wallet SET cached_balance = cached_balance + ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE wallet_id = ?",
            (amount, wallet_id),
        )

    return {
        "entry_id": entry_id,
        "wallet_id": wallet_id,
        "user_id": user_id,
        "slot_id": slot_id,
        "amount": amount,
        "entry_type": entry_type,
        "new_balance": current_bal + amount,
    }
