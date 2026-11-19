#!/usr/bin/env python3
# scripts/init_db.py
"""
Initialises the CampusBite SQLite database with all 10 core relational
entities as defined in SRS Section 3.4.

Run once:   python scripts/init_db.py
Re-run is idempotent (CREATE TABLE IF NOT EXISTS).

Entities:
  1.  User
  2.  Zone
  3.  Vendor
  4.  MenuItem
  5.  PickupSlot
  6.  OrderRecord
  7.  OrderItem
  8.  Wallet
  9.  LedgerEntry
  10. EscrowHold
  11. Delivery       (transport record — referenced in SRS §3.4 as Delivery entity)
"""

import sqlite3
import sys
from pathlib import Path

# Allow running directly from project root: python scripts/init_db.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import Config

# ---------------------------------------------------------------------------
# DDL — ordered so foreign-key references always point to already-created tables
# ---------------------------------------------------------------------------
DDL_STATEMENTS: list[str] = [

    # ------------------------------------------------------------------
    # 1. User  — students, riders, vendor admins, platform admin
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS User (
        user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name     TEXT    NOT NULL,
        email         TEXT    NOT NULL UNIQUE,
        phone         TEXT    NOT NULL UNIQUE,
        password_hash TEXT    NOT NULL,
        role          TEXT    NOT NULL
                              CHECK (role IN ('student', 'rider', 'vendor_admin', 'admin')),
        is_active     INTEGER NOT NULL DEFAULT 1,
        created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,

    # ------------------------------------------------------------------
    # 2. Zone  — referenced by Vendor (pickup hub) and Delivery (drop-off)
    #
    #   zone_type = 'reading_hub'     → Silent Reading Zones
    #                                   (STMB Library, cubicles, labs)
    #                                   API MUST return HTTP 422 for delivery
    #                                   requests targeting these zones.
    #
    #   zone_type = 'non_reading_hub' → Valid drop-off points
    #                                   (Gazebos, Hostels, Courtyards)
    #                                   delivery_fee = 50 KES internal,
    #                                                  100+ KES hostels.
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS Zone (
        zone_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        name          TEXT    NOT NULL UNIQUE,
        zone_type     TEXT    NOT NULL
                              CHECK (zone_type IN ('reading_hub', 'non_reading_hub')),
        delivery_fee  INTEGER NOT NULL DEFAULT 50,
        latitude      REAL,
        longitude     REAL,
        description   TEXT
    );
    """,

    # ------------------------------------------------------------------
    # 3. Vendor  — food stall / cafeteria, located in a Zone
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS Vendor (
        vendor_id     INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_id      INTEGER NOT NULL REFERENCES User(user_id)   ON DELETE RESTRICT,
        zone_id       INTEGER NOT NULL REFERENCES Zone(zone_id)   ON DELETE RESTRICT,
        name          TEXT    NOT NULL,
        description   TEXT,
        is_open       INTEGER NOT NULL DEFAULT 1,
        created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,

    # ------------------------------------------------------------------
    # 4. MenuItem
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS MenuItem (
        item_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        vendor_id     INTEGER NOT NULL REFERENCES Vendor(vendor_id) ON DELETE CASCADE,
        name          TEXT    NOT NULL,
        description   TEXT,
        price         INTEGER NOT NULL,   -- KES (integer, no float rounding issues)
        category      TEXT,
        is_available  INTEGER NOT NULL DEFAULT 1,
        image_url     TEXT
    );
    """,

    # ------------------------------------------------------------------
    # 5. PickupSlot  — vendor capacity caps
    #    Booking endpoint returns HTTP 409 Conflict when booked_count >= capacity.
    #    The CHECK constraint is a last-resort DB-level guard.
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS PickupSlot (
        slot_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        vendor_id     INTEGER NOT NULL REFERENCES Vendor(vendor_id) ON DELETE CASCADE,
        slot_time     TEXT    NOT NULL,   -- ISO-8601 datetime string
        capacity      INTEGER NOT NULL DEFAULT 10,
        booked_count  INTEGER NOT NULL DEFAULT 0,
        CHECK (booked_count <= capacity)
    );
    """,

    # ------------------------------------------------------------------
    # 6. OrderRecord  (SRS §3.4 name: OrderRecord / Order)
    #    handover_code: 4-digit string generated at order confirmation.
    #    Handover endpoint returns HTTP 403 Forbidden on mismatch.
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS OrderRecord (
        order_id      INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id    INTEGER NOT NULL REFERENCES User(user_id)       ON DELETE RESTRICT,
        vendor_id     INTEGER NOT NULL REFERENCES Vendor(vendor_id)   ON DELETE RESTRICT,
        slot_id       INTEGER          REFERENCES PickupSlot(slot_id) ON DELETE SET NULL,
        drop_zone_id  INTEGER          REFERENCES Zone(zone_id)       ON DELETE SET NULL,
        status        TEXT    NOT NULL DEFAULT 'pending'
                                       CHECK (status IN (
                                           'pending', 'confirmed', 'ready',
                                           'in_transit', 'delivered',
                                           'cancelled', 'refunded'
                                       )),
        handover_code TEXT,
        total_amount  INTEGER NOT NULL,   -- KES
        created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        updated_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,

    # ------------------------------------------------------------------
    # 7. OrderItem  — line items within an order
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS OrderItem (
        order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id      INTEGER NOT NULL REFERENCES OrderRecord(order_id) ON DELETE CASCADE,
        item_id       INTEGER NOT NULL REFERENCES MenuItem(item_id)     ON DELETE RESTRICT,
        quantity      INTEGER NOT NULL CHECK (quantity > 0),
        unit_price    INTEGER NOT NULL   -- price snapshot at order placement time
    );
    """,

    # ------------------------------------------------------------------
    # 8. Wallet  — one wallet per user
    #    INVARIANT: cached_balance == SUM(LedgerEntry.amount) for this wallet.
    #    cached_balance must be updated atomically alongside every LedgerEntry insert.
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS Wallet (
        wallet_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id         INTEGER NOT NULL UNIQUE REFERENCES User(user_id) ON DELETE CASCADE,
        cached_balance  INTEGER NOT NULL DEFAULT 0,
        updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,

    # ------------------------------------------------------------------
    # 9. LedgerEntry  — append-only financial audit log
    #    Types:
    #      TOPUP          — student loads money into wallet
    #      DEBIT_ESCROW   — funds ring-fenced at order placement
    #      CREDIT_RELEASE — vendor receives payment on handover confirm
    #      REFUND         — escrowed funds returned on cancellation
    #
    #    Invariant maintained by application layer (atomic_transaction):
    #      Wallet.cached_balance == SUM(LedgerEntry.amount) WHERE wallet_id = ?
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS LedgerEntry (
        entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
        wallet_id   INTEGER NOT NULL REFERENCES Wallet(wallet_id)      ON DELETE RESTRICT,
        order_id    INTEGER          REFERENCES OrderRecord(order_id)   ON DELETE SET NULL,
        entry_type  TEXT    NOT NULL CHECK (entry_type IN (
                                'TOPUP',
                                'DEBIT_ESCROW',
                                'CREDIT_RELEASE',
                                'REFUND'
                            )),
        amount      INTEGER NOT NULL,   -- positive = credit, negative = debit (KES)
        description TEXT,
        created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,

    # ------------------------------------------------------------------
    # 10. EscrowHold  — links an order to its ring-fenced funds
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS EscrowHold (
        escrow_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id    INTEGER NOT NULL UNIQUE REFERENCES OrderRecord(order_id) ON DELETE CASCADE,
        wallet_id   INTEGER NOT NULL        REFERENCES Wallet(wallet_id)     ON DELETE RESTRICT,
        amount      INTEGER NOT NULL,   -- KES ring-fenced
        status      TEXT    NOT NULL DEFAULT 'held'
                            CHECK (status IN ('held', 'released', 'refunded')),
        created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        resolved_at TEXT
    );
    """,

    # ------------------------------------------------------------------
    # 11. Delivery  — rider assignment and delivery tracking record
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS Delivery (
        delivery_id  INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id     INTEGER NOT NULL UNIQUE REFERENCES OrderRecord(order_id) ON DELETE CASCADE,
        rider_id     INTEGER NOT NULL        REFERENCES User(user_id)         ON DELETE RESTRICT,
        drop_zone_id INTEGER NOT NULL        REFERENCES Zone(zone_id)         ON DELETE RESTRICT,
        status       TEXT    NOT NULL DEFAULT 'assigned'
                             CHECK (status IN ('assigned', 'picked_up', 'delivered', 'failed')),
        picked_up_at TEXT,
        delivered_at TEXT
    );
    """,

    # ------------------------------------------------------------------
    # Indexes for hot query paths
    # ------------------------------------------------------------------
    "CREATE INDEX IF NOT EXISTS idx_order_student    ON OrderRecord(student_id);",
    "CREATE INDEX IF NOT EXISTS idx_order_vendor     ON OrderRecord(vendor_id);",
    "CREATE INDEX IF NOT EXISTS idx_order_status     ON OrderRecord(status);",
    "CREATE INDEX IF NOT EXISTS idx_ledger_wallet    ON LedgerEntry(wallet_id);",
    "CREATE INDEX IF NOT EXISTS idx_ledger_order     ON LedgerEntry(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_slot_vendor      ON PickupSlot(vendor_id);",
    "CREATE INDEX IF NOT EXISTS idx_menuitem_vendor  ON MenuItem(vendor_id);",
    "CREATE INDEX IF NOT EXISTS idx_vendor_zone      ON Vendor(zone_id);",
]


def init_database(db_path: str = Config.DATABASE) -> None:
    """Create all tables and indexes. Idempotent — safe to re-run."""
    conn = sqlite3.connect(db_path)
    try:
        # Enable FK enforcement on this init connection
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")

        for stmt in DDL_STATEMENTS:
            stripped = stmt.strip()
            if stripped:
                conn.executescript(stripped)

        conn.commit()
        print(f"[init_db] ✅  Database initialised at: {db_path}")
        print("[init_db]    Tables: User, Zone, Vendor, MenuItem, PickupSlot,")
        print("[init_db]            OrderRecord, OrderItem, Wallet, LedgerEntry,")
        print("[init_db]            EscrowHold, Delivery")
    except sqlite3.Error as exc:
        conn.rollback()
        print(f"[init_db] ❌  Error during initialisation: {exc}", file=sys.stderr)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_database()
