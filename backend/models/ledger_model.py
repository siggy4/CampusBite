# backend/models/ledger_model.py
"""
Data-access layer for Wallet, LedgerEntry, and EscrowHold entities.

Covers FR-020 – FR-024:
  FR-020  Wallet balance read
  FR-021  TOPUP ledger entry
  FR-022  DEBIT_ESCROW on order placement
  FR-023  CREDIT_RELEASE on handover confirmation
  FR-024  REFUND on cancellation

Financial invariant enforced here:
  Wallet.cached_balance == SUM(LedgerEntry.amount) WHERE wallet_id = ?

All writes use atomic_transaction() (BEGIN IMMEDIATE) to prevent
concurrent balance corruption.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal, Optional

from backend.database import atomic_transaction, get_db

LedgerEntryType = Literal["TOPUP", "DEBIT_ESCROW", "CREDIT_RELEASE", "REFUND"]
EscrowStatus = Literal["held", "released", "refunded"]


# ---------------------------------------------------------------------------
# Domain dataclasses
# ---------------------------------------------------------------------------

@dataclass
class Wallet:
    wallet_id: int
    user_id: int
    cached_balance: int     # KES; invariant: == SUM(LedgerEntry.amount)
    updated_at: str


@dataclass
class LedgerEntry:
    entry_id: int
    wallet_id: int
    order_id: Optional[int]
    entry_type: LedgerEntryType
    amount: int             # KES; positive = credit, negative = debit
    description: Optional[str]
    created_at: str


@dataclass
class EscrowHold:
    escrow_id: int
    order_id: int
    wallet_id: int
    amount: int
    status: EscrowStatus
    created_at: str
    resolved_at: Optional[str]


# ---------------------------------------------------------------------------
# Wallet queries
# ---------------------------------------------------------------------------

def _row_to_wallet(row: sqlite3.Row) -> Wallet:
    return Wallet(
        wallet_id=row["wallet_id"],
        user_id=row["user_id"],
        cached_balance=row["cached_balance"],
        updated_at=row["updated_at"],
    )


def get_wallet_by_user(user_id: int) -> Optional[Wallet]:
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM Wallet WHERE user_id = ?", (user_id,)
        ).fetchone()
    return _row_to_wallet(row) if row else None


def create_wallet(user_id: int) -> Wallet:
    """Create a zero-balance wallet for a new user."""
    with get_db() as db:
        cur = db.execute(
            "INSERT INTO Wallet (user_id, cached_balance) VALUES (?, 0)",
            (user_id,),
        )
        row = db.execute(
            "SELECT * FROM Wallet WHERE wallet_id = ?", (cur.lastrowid,)
        ).fetchone()
    return _row_to_wallet(row)


# ---------------------------------------------------------------------------
# Ledger entry writes (always atomic)
# ---------------------------------------------------------------------------

def _append_ledger_entry(
    db: sqlite3.Connection,
    wallet_id: int,
    entry_type: LedgerEntryType,
    amount: int,
    order_id: Optional[int] = None,
    description: Optional[str] = None,
) -> LedgerEntry:
    """
    Insert a LedgerEntry AND update Wallet.cached_balance atomically.
    Caller must already be inside an atomic_transaction() block.
    """
    cur = db.execute(
        """
        INSERT INTO LedgerEntry (wallet_id, order_id, entry_type, amount, description)
        VALUES (?, ?, ?, ?, ?)
        """,
        (wallet_id, order_id, entry_type, amount, description),
    )
    entry_id = cur.lastrowid

    db.execute(
        """
        UPDATE Wallet
           SET cached_balance = cached_balance + ?,
               updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
         WHERE wallet_id = ?
        """,
        (amount, wallet_id),
    )

    row = db.execute(
        "SELECT * FROM LedgerEntry WHERE entry_id = ?", (entry_id,)
    ).fetchone()
    return LedgerEntry(
        entry_id=row["entry_id"],
        wallet_id=row["wallet_id"],
        order_id=row["order_id"],
        entry_type=row["entry_type"],
        amount=row["amount"],
        description=row["description"],
        created_at=row["created_at"],
    )


def topup(user_id: int, amount: int) -> tuple[Wallet, LedgerEntry]:
    """FR-021: Credit a student wallet (TOPUP)."""
    if amount <= 0:
        raise ValueError("Top-up amount must be positive.")
    with atomic_transaction() as db:
        wallet_row = db.execute(
            "SELECT * FROM Wallet WHERE user_id = ?", (user_id,)
        ).fetchone()
        if not wallet_row:
            raise LookupError(f"No wallet for user_id={user_id}")
        entry = _append_ledger_entry(
            db, wallet_row["wallet_id"], "TOPUP", amount,
            description=f"Wallet top-up: KES {amount}"
        )
        wallet_row = db.execute(
            "SELECT * FROM Wallet WHERE wallet_id = ?", (wallet_row["wallet_id"],)
        ).fetchone()
    return _row_to_wallet(wallet_row), entry


def debit_escrow(
    user_id: int,
    order_id: int,
    amount: int,
) -> tuple[Wallet, LedgerEntry, EscrowHold]:
    """
    FR-022: Ring-fence funds for a new order.
    Uses BEGIN IMMEDIATE to prevent concurrent overspend.
    Raises InsufficientFundsError if balance < amount.
    """
    if amount <= 0:
        raise ValueError("Escrow amount must be positive.")
    with atomic_transaction() as db:
        wallet_row = db.execute(
            "SELECT * FROM Wallet WHERE user_id = ?", (user_id,)
        ).fetchone()
        if not wallet_row:
            raise LookupError(f"No wallet for user_id={user_id}")
        if wallet_row["cached_balance"] < amount:
            raise InsufficientFundsError(
                f"Balance KES {wallet_row['cached_balance']} < required KES {amount}"
            )
        entry = _append_ledger_entry(
            db, wallet_row["wallet_id"], "DEBIT_ESCROW", -amount,
            order_id=order_id,
            description=f"Escrow hold for order #{order_id}: KES {amount}"
        )
        cur = db.execute(
            """
            INSERT INTO EscrowHold (order_id, wallet_id, amount, status)
            VALUES (?, ?, ?, 'held')
            """,
            (order_id, wallet_row["wallet_id"], amount),
        )
        escrow_id = cur.lastrowid
        wallet_row = db.execute(
            "SELECT * FROM Wallet WHERE wallet_id = ?", (wallet_row["wallet_id"],)
        ).fetchone()
        escrow_row = db.execute(
            "SELECT * FROM EscrowHold WHERE escrow_id = ?", (escrow_id,)
        ).fetchone()
    return (
        _row_to_wallet(wallet_row),
        entry,
        _row_to_escrow(escrow_row),
    )


def release_escrow(order_id: int, vendor_user_id: int) -> LedgerEntry:
    """
    FR-023: Release held funds to vendor wallet after handover confirmation.
    Creates CREDIT_RELEASE entry in vendor wallet; marks EscrowHold as 'released'.
    """
    with atomic_transaction() as db:
        escrow_row = db.execute(
            "SELECT * FROM EscrowHold WHERE order_id = ? AND status = 'held'",
            (order_id,),
        ).fetchone()
        if not escrow_row:
            raise LookupError(f"No active escrow hold for order_id={order_id}")
        vendor_wallet = db.execute(
            "SELECT * FROM Wallet WHERE user_id = ?", (vendor_user_id,)
        ).fetchone()
        if not vendor_wallet:
            raise LookupError(f"No wallet for vendor user_id={vendor_user_id}")
        entry = _append_ledger_entry(
            db, vendor_wallet["wallet_id"], "CREDIT_RELEASE", escrow_row["amount"],
            order_id=order_id,
            description=f"Payment released for order #{order_id}: KES {escrow_row['amount']}"
        )
        db.execute(
            """
            UPDATE EscrowHold
               SET status = 'released',
                   resolved_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
             WHERE escrow_id = ?
            """,
            (escrow_row["escrow_id"],),
        )
    return entry


def refund_escrow(order_id: int) -> LedgerEntry:
    """FR-024: Return ring-fenced funds to student on order cancellation (REFUND)."""
    with atomic_transaction() as db:
        escrow_row = db.execute(
            "SELECT * FROM EscrowHold WHERE order_id = ? AND status = 'held'",
            (order_id,),
        ).fetchone()
        if not escrow_row:
            raise LookupError(f"No active escrow for order_id={order_id}")
        entry = _append_ledger_entry(
            db, escrow_row["wallet_id"], "REFUND", escrow_row["amount"],
            order_id=order_id,
            description=f"Refund for cancelled order #{order_id}: KES {escrow_row['amount']}"
        )
        db.execute(
            """
            UPDATE EscrowHold
               SET status = 'refunded',
                   resolved_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
             WHERE escrow_id = ?
            """,
            (escrow_row["escrow_id"],),
        )
    return entry


def get_ledger_history(wallet_id: int) -> list[LedgerEntry]:
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM LedgerEntry WHERE wallet_id = ? ORDER BY created_at DESC",
            (wallet_id,),
        ).fetchall()
    return [
        LedgerEntry(
            entry_id=r["entry_id"],
            wallet_id=r["wallet_id"],
            order_id=r["order_id"],
            entry_type=r["entry_type"],
            amount=r["amount"],
            description=r["description"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


def verify_ledger_invariant(wallet_id: int) -> bool:
    """
    Audit helper: confirms Wallet.cached_balance == SUM(LedgerEntry.amount).
    Returns True if invariant holds.
    """
    with get_db() as db:
        wallet = db.execute(
            "SELECT cached_balance FROM Wallet WHERE wallet_id = ?", (wallet_id,)
        ).fetchone()
        total = db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM LedgerEntry WHERE wallet_id = ?",
            (wallet_id,),
        ).fetchone()
    return wallet is not None and wallet["cached_balance"] == total["s"]


# ---------------------------------------------------------------------------
# Row converters
# ---------------------------------------------------------------------------

def _row_to_escrow(row: sqlite3.Row) -> EscrowHold:
    return EscrowHold(
        escrow_id=row["escrow_id"],
        order_id=row["order_id"],
        wallet_id=row["wallet_id"],
        amount=row["amount"],
        status=row["status"],
        created_at=row["created_at"],
        resolved_at=row["resolved_at"],
    )


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class InsufficientFundsError(Exception):
    """Raised when a student's wallet balance is below the required escrow amount."""
